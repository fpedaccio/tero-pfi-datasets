"""Bandeja, detalle del mensaje, analisis en vivo y vista de privacidad.

Todo lo que devuelve contenido de correos pasa por ``PoliticaDeContenido``
(ver ``serializers.py``): el nivel de visibilidad del tenant decide si la
respuesta lleva el texto original, el anonimizado o ninguno. El veredicto y los
metadatos se ven siempre: la politica regula el contenido, no la proteccion.

El camino de excepcion es explicito y auditado: ``POST /messages/{id}/abrir-original``
("break-glass") le da a un administrador el original de un mensaje puntual, y
cada apertura queda en el registro de auditoria con el email real de quien
abrio y su motivo. No hay desbloqueos persistentes: mirar dos veces es auditar
dos veces.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func

from antiphishing.api.deps import (
    get_current_user,
    get_pipeline,
    get_scope,
    politica_de_contenido,
    requiere_rol,
)
from antiphishing.api.schemas import (
    JERARQUIA_DE_ROLES,
    AbrirOriginalIn,
    AnalyzeLoteIn,
    AnalyzeLoteItemOut,
    AnalyzeLoteOut,
    AnalyzeRequest,
    AnalyzeResponse,
    FeedbackIn,
    FeedbackOut,
    InboxPage,
    MarcadoLegitimoOut,
    MessageDetail,
    PrivacyView,
)
from antiphishing.api.serializers import (
    POLITICA_COMPLETA,
    PoliticaDeContenido,
    message_to_detail,
    message_to_summary,
    verdict_row_to_out,
    verdict_to_out,
)
from antiphishing.models_db import (
    DIAS_DE_CONFIANZA,
    AuditLog,
    Feedback,
    Mailbox,
    Message,
    User,
)
from antiphishing.persistence import make_vault
from antiphishing.pipeline import AnalysisPipeline, normalized_from_raw_text
from antiphishing.retroalimentacion import reevaluar_remitente
from antiphishing.tenancy import TenantScope

router = APIRouter(tags=["bandeja"])

# Que hacer, en una linea, para quien no sabe de seguridad. Espeja las consignas
# de `frontend/src/lib/riesgo.ts`: la escala tiene que decir lo mismo en el panel,
# en la extension y en la lista.
CONSIGNA_POR_NIVEL = {
    "limpio": "Se puede tratar como un correo normal.",
    "sospechoso": "Leerlo con atencion antes de responder.",
    "riesgoso": "Verificar por otro canal antes de actuar.",
    "critico": "No responder ni ejecutar lo que pide.",
}


@router.get("/inbox", response_model=InboxPage)
def get_inbox(
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    politica: PoliticaDeContenido = Depends(politica_de_contenido),
    level: str | None = Query(default=None, description="limpio|sospechoso|riesgoso|critico"),
    mailbox: str | None = Query(default=None),
    only_alerts: bool = Query(default=False),
    limit: int = Query(default=100, le=500),
) -> InboxPage:
    """Correos visibles del tenant, del mas reciente al mas antiguo.

    Los correos que todavia no tienen veredicto se puntuan en el momento, para
    que la bandeja nunca aparezca vacia de resultados despues de un seed.
    """
    scored = pipeline.score_pending()
    if scored:
        scope.session.commit()

    stmt = (
        scope.select(Message)
        .where(Message.is_history.is_(False))
        .order_by(Message.received_at.desc())
    )
    if mailbox:
        stmt = stmt.where(Message.mailbox == mailbox.lower())

    rows = scope.all(stmt)
    summaries = [message_to_summary(row, politica) for row in rows]

    if level:
        summaries = [s for s in summaries if s.level == level]
    if only_alerts:
        summaries = [s for s in summaries if s.level and s.level != "limpio"]

    return InboxPage(
        tenant_id=scope.tenant_id,
        total=len(summaries),
        messages=summaries[:limit],
    )


@router.get("/messages/{message_id}", response_model=MessageDetail)
def get_message(
    message_id: int,
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    politica: PoliticaDeContenido = Depends(politica_de_contenido),
) -> MessageDetail:
    row = scope.get(Message, message_id)
    if row is None:
        # Tambien es 404 si el correo pertenece a otro tenant: los dos casos son
        # indistinguibles a proposito, para no filtrar la existencia de datos
        # ajenos por diferencia de respuesta.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mensaje no encontrado.")

    if row.verdict is None and not row.is_history:
        pipeline.score_row(row)
        scope.session.commit()

    return message_to_detail(row, politica)


@router.post("/messages/{message_id}/rescore", response_model=MessageDetail)
def rescore_message(
    message_id: int,
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    politica: PoliticaDeContenido = Depends(politica_de_contenido),
    usuario: User = Depends(requiere_rol("analista")),
) -> MessageDetail:
    """Vuelve a evaluar un mensaje con la configuracion actual del motor."""
    row = scope.get(Message, message_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mensaje no encontrado.")
    pipeline.score_row(row, overwrite=True)
    scope.session.commit()
    return message_to_detail(row, politica)


@router.post("/messages/{message_id}/abrir-original", response_model=MessageDetail)
def abrir_original(
    message_id: int,
    payload: AbrirOriginalIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(requiere_rol("administrador")),
) -> MessageDetail:
    """Break-glass: el contenido original de UN mensaje, con constancia.

    Bajo politica restringida el administrador no lee la bandeja completa, pero
    un incidente real puede exigir ver el correo tal como llego. Este endpoint
    lo permite mensaje por mensaje, y cada apertura queda en el registro de
    auditoria con el email de quien abrio y el motivo que declaro. Esa
    constancia es el disuasivo: se puede mirar, pero nunca en silencio.
    """
    row = scope.get(Message, message_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mensaje no encontrado.")

    scope.add(
        AuditLog(
            actor=usuario.email,
            action="mensaje:abrir-original",
            target=row.message_id,
            # Referencias y motivo; jamas el asunto ni el contenido.
            detail={"mensaje": row.id, "motivo": payload.motivo},
        )
    )
    scope.session.commit()

    return message_to_detail(row, POLITICA_COMPLETA)


@router.get("/messages/{message_id}/privacy", response_model=PrivacyView)
def get_privacy_view(
    message_id: int,
    scope: TenantScope = Depends(get_scope),
    politica: PoliticaDeContenido = Depends(politica_de_contenido),
    usuario: User = Depends(requiere_rol("administrador")),
) -> PrivacyView:
    """Original y anonimizado lado a lado.

    Es la demostracion visual de la garantia de privacidad: a la derecha esta el
    unico texto que la plataforma enviaria a una inferencia remota. Muestra el
    original, asi que exige rol administrador; y si la politica del tenant no es
    "completo", cada consulta queda auditada igual que un break-glass.
    """
    row = scope.get(Message, message_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mensaje no encontrado.")

    if politica.fuente_para(row) != "original":
        scope.add(
            AuditLog(
                actor=usuario.email,
                action="privacidad:ver-original",
                target=row.message_id,
                detail={"mensaje": row.id},
            )
        )
        scope.session.commit()

    vault = make_vault(scope.tenant_id)
    mapping = vault.unseal(row.pii_map)

    return PrivacyView(
        message_id=row.id,
        original=f"{row.subject}\n\n{row.body_text}".strip(),
        anonymized=row.anonymized_text or "",
        pii_counts=dict(row.pii_counts or {}),
        markers=sorted(mapping),
        reconstructible=bool(mapping),
        # La leyenda dice "no se detecto", no "no contenia". La diferencia importa:
        # la ausencia de marcadores significa que el detector no encontro nada, no
        # que el mensaje este libre de datos personales. Afirmar lo segundo seria
        # que la pantalla que sirve de evidencia de la garantia de privacidad
        # prometa mas de lo que el sistema puede saber.
        note=(
            "Los datos sensibles se reemplazaron por marcadores antes de cualquier "
            "inferencia. La correspondencia queda cifrada con una clave derivada de "
            "este tenant, de modo que solo se puede reconstruir dentro de la empresa."
            if mapping
            else "No se detecto informacion personal identificable en este mensaje."
        ),
    )


@router.post("/analyze", response_model=AnalyzeResponse)
def analyze_email(
    payload: AnalyzeRequest,
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
    usuario: User = Depends(get_current_user),
) -> AnalyzeResponse:
    """Evalua un correo pegado a mano, sin guardar nada.

    Es el momento mas demostrativo de la exposicion: se pega un correo, se ve el
    puntaje con la evidencia de cada capa, y no queda rastro en la base. Lo puede
    usar cualquier rol, incluido un lector: es el endpoint de la extension de
    Chrome, donde el empleado analiza su propio correo, y un analisis efimero no
    configura nada ni expone datos de terceros.
    """
    mailbox = payload.mailbox
    if not mailbox:
        first = scope.first(scope.select(Mailbox).order_by(Mailbox.email))
        if first is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El tenant no tiene casillas cargadas.",
            )
        mailbox = first.email

    email = normalized_from_raw_text(
        tenant_id=scope.tenant_id,
        mailbox=mailbox,
        sender=payload.sender,
        subject=payload.subject,
        body=payload.body,
        received_at=payload.received_at,
    )

    guardado = (
        _buscar_en_bandeja(scope, usuario, email.sender.email, payload.subject, payload.mailbox)
        if payload.buscar_en_bandeja
        else None
    )
    if guardado is not None and guardado.verdict is not None:
        # El veredicto de la bandeja se calculo con el correo completo -encabezados,
        # SPF/DKIM/DMARC, fecha real de recepcion- y es el mismo que ve el panel.
        # El de la extension sale de lo que se lee en la pagina: sin
        # autenticacion y con la hora de lectura en lugar de la de llegada.
        return AnalyzeResponse(
            verdict=verdict_row_to_out(guardado.verdict),
            anonymized_text=guardado.anonymized_text,
            pii_counts=dict(guardado.pii_counts or {}),
            origen="bandeja",
            message_id=guardado.id,
        )

    verdict = pipeline.evaluate_email(email)
    anonymization = pipeline.anonymizer.anonymize(email.text_for_model)

    return AnalyzeResponse(
        verdict=verdict_to_out(verdict, pipeline.engine.semantic_backend),
        anonymized_text=anonymization.text,
        pii_counts=dict(anonymization.counts),
        # Encontrado pero sin veredicto (entro como historial): el analisis es
        # el de recien, pero responder igual se puede, porque el correo existe.
        message_id=guardado.id if guardado is not None else None,
    )


def _buscar_en_bandeja(
    scope: TenantScope, usuario: User, remitente: str, asunto: str, casilla: str
) -> Message | None:
    """El correo ingerido que corresponde al que la extension tiene abierto.

    La pagina no expone el Message-ID, que es la clave con que se guarda, asi
    que se busca por lo que si muestra: remitente, asunto y casilla. Si hay
    varios (un hilo con el mismo asunto), gana el mas reciente, que es el que
    el proveedor muestra abierto.

    Un lector solo encuentra correos de su propia casilla, la misma regla que
    rige para responder: sin ella podria leer el veredicto de un correo ajeno
    adivinando remitente y asunto.
    """
    remitente = (remitente or "").strip().lower()
    if not remitente:
        return None
    consulta = (
        scope.select(Message)
        .where(Message.sender_email == remitente)
        .where(func.lower(func.trim(Message.subject)) == (asunto or "").strip().lower())
    )
    if JERARQUIA_DE_ROLES.get(usuario.role, -1) < JERARQUIA_DE_ROLES["analista"]:
        if usuario.mailbox is None:
            return None
        consulta = consulta.where(Message.mailbox == usuario.mailbox.email)
    elif casilla:
        consulta = consulta.where(Message.mailbox == casilla.strip().lower())
    return scope.first(consulta.order_by(Message.received_at.desc()))


@router.post("/analyze/lote", response_model=AnalyzeLoteOut)
def analyze_lote(
    payload: AnalyzeLoteIn,
    scope: TenantScope = Depends(get_scope),
    pipeline: AnalysisPipeline = Depends(get_pipeline),
) -> AnalyzeLoteOut:
    """Evalua varios correos de una sola vez, sin guardar nada.

    Lo usa la extension para marcar la **lista** del buzon, antes de abrir nada.
    Existe como lote y no como N llamadas porque una pantalla de Gmail son unas
    cincuenta filas: cincuenta peticiones significarian cincuenta arranques del
    motor y una espera que nadie tolera.

    Lo que llega de cada fila es lo poco que el buzon muestra -remitente, asunto
    y el fragmento-, asi que el veredicto se marca ``preliminar``: la lectura
    definitiva es la de ``POST /api/analyze`` sobre el cuerpo completo, cuando la
    persona abre el mensaje. Prometer lo mismo con menos evidencia seria mentir
    sobre la confianza del resultado.

    Igual que el analisis individual, es efimero: no persiste ni el texto ni el
    veredicto.
    """
    casilla_por_defecto = ""
    resultados: list[AnalyzeLoteItemOut] = []

    for item in payload.mensajes:
        casilla = item.mailbox or casilla_por_defecto
        if not casilla:
            primera = scope.first(scope.select(Mailbox).order_by(Mailbox.email))
            casilla = primera.email if primera is not None else "desconocida@local"
            casilla_por_defecto = casilla

        email = normalized_from_raw_text(
            tenant_id=scope.tenant_id,
            mailbox=casilla,
            sender=item.sender,
            subject=item.subject,
            body=item.body,
        )
        veredicto = pipeline.evaluate_email(email)
        resultados.append(
            AnalyzeLoteItemOut(
                id=item.id,
                risk=veredicto.risk,
                level=veredicto.level,
                consigna=CONSIGNA_POR_NIVEL.get(veredicto.level, ""),
                triggered_layers=list(veredicto.triggered_layers or ()),
                preliminar=True,
            )
        )

    return AnalyzeLoteOut(resultados=resultados)


@router.post("/messages/{message_id}/feedback", response_model=FeedbackOut)
def submit_feedback(
    message_id: int,
    payload: FeedbackIn,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(get_current_user),
) -> FeedbackOut:
    """Registra la retroalimentacion del usuario sobre una alerta.

    La Seccion 3.3 la describe como insumo del reentrenamiento: reportar,
    ignorar o confirmar la legitimidad de un mensaje senalado. Pueden hacerlo
    los analistas (o superiores) sobre cualquier mensaje, y un lector solo
    sobre los correos de SU casilla vinculada: el empleado siempre puede
    reportar su propio correo.
    """
    row = scope.get(Message, message_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mensaje no encontrado.")

    if JERARQUIA_DE_ROLES.get(usuario.role, -1) < JERARQUIA_DE_ROLES["analista"]:
        casilla = usuario.mailbox
        if casilla is None or row.mailbox != casilla.email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Un lector solo puede reportar correos de su propia casilla.",
            )

    valid = {"reportar", "ignorar", "legitimo"}
    if payload.action not in valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Accion invalida. Validas: {', '.join(sorted(valid))}.",
        )

    # El alcance de una confirmacion de legitimidad depende del rol, y esa es la
    # pieza central de la correccion.
    #
    # Confirmar como legitimo **apaga** senales de la capa 2. Si cualquiera
    # pudiera hacerlo para toda la empresa, un atacante con la casilla de menor
    # privilegio tomada se manda un correo a si mismo, aprieta el boton y apaga
    # la novedad de su propio dominio para todos. Por eso la confirmacion nace
    # valiendo solo dentro de la casilla desde la que se escribio -donde no le
    # da al atacante nada que no tuviera- y solo quien decide por terceros
    # -administrador o propietario- la hace valer para la empresa entera.
    #
    # Reportar un fraude no lleva ninguna de estas trabas: acusar es barato y
    # el costo de no poder hacerlo es que el fraude siga su curso.
    es_confirmacion = payload.action == "legitimo"
    decide_por_terceros = (
        JERARQUIA_DE_ROLES.get(usuario.role, -1) >= JERARQUIA_DE_ROLES["administrador"]
    )
    alcance = "empresa" if (es_confirmacion and decide_por_terceros) else "usuario"
    vence = datetime.now() + timedelta(days=DIAS_DE_CONFIANZA) if es_confirmacion else None

    feedback = Feedback(
        message_pk=row.id,
        action=payload.action,
        actor=usuario.email,
        comment=payload.comment,
        scope=alcance,
        expires_at=vence,
    )
    scope.add(feedback)

    scope.add(
        AuditLog(
            actor=usuario.email,
            action=f"feedback:{payload.action}",
            target=row.message_id,
            # Solo referencias: el asunto es contenido del correo y la tabla de
            # auditoria se sirve entera por GET /api/audit.
            # El alcance si se asienta: es lo que distingue una confirmacion que
            # afecta a una casilla de una que afecta a la empresa entera.
            detail={"mensaje": row.id, "alcance": alcance},
        )
    )
    scope.session.commit()

    # RF-11: el feedback concluyente cambia el contexto del remitente, y sus
    # demas correos se reevaluan para que el efecto sea inmediato.
    if payload.action in ("reportar", "legitimo"):
        reevaluar_remitente(scope, row.sender_email, excluir_pk=row.id)
        scope.session.commit()

    return FeedbackOut(id=feedback.id, action=feedback.action, created_at=feedback.created_at)


@router.get("/feedback/legitimos", response_model=list[MarcadoLegitimoOut])
def listar_marcados_legitimos(
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(get_current_user),
) -> list[MarcadoLegitimoOut]:
    """Los remitentes que alguien confirmo como legitimos y siguen vigentes.

    Existe para que la revocacion se pueda usar. Una confirmacion apaga senales
    de la capa 2, asi que la empresa tiene que poder ver cuales estan activas,
    quien las dejo y cuando vencen; sin esta lista la confianza es un efecto
    invisible que se acumula solo.

    Quien administra ve las de toda la empresa. El resto ve las suyas: la
    propia, la que puede revocar sin pedirle permiso a nadie. No es una regla
    de visibilidad nueva sino la misma que ya rige para revocar.

    No se listan las vencidas ni las revocadas, porque la pregunta que esta
    pantalla contesta es "que esta apagando senales **ahora**". El historial
    completo esta en el registro de actividad.
    """
    stmt = (
        scope.select(Feedback)
        .join(Message, Message.id == Feedback.message_pk)
        .where(Feedback.action == "legitimo")
        .where(Message.tenant_id == scope.tenant_id)
        .add_columns(Message.sender_email, Message.mailbox)
        .order_by(Feedback.created_at.desc())
    )

    administra = JERARQUIA_DE_ROLES.get(usuario.role, -1) >= JERARQUIA_DE_ROLES["administrador"]
    if not administra:
        stmt = stmt.where(Feedback.actor == usuario.email)

    return [
        MarcadoLegitimoOut(
            id=fila.id,
            sender_email=remitente or "",
            scope=fila.scope,
            mailbox=buzon or "",
            actor=fila.actor,
            created_at=fila.created_at,
            expires_at=fila.expires_at,
        )
        for fila, remitente, buzon in scope.session.execute(stmt).all()
        # El filtro de vigencia va en Python y no en SQL a proposito: `is_active`
        # es la definicion unica de "cuenta todavia" y la comparte con el motor.
        # Duplicarla como condicion SQL es como se desincronizan estas cosas.
        if fila.is_active
    ]


@router.delete("/feedback/{feedback_id}", status_code=status.HTTP_204_NO_CONTENT)
def revocar_feedback(
    feedback_id: int,
    scope: TenantScope = Depends(get_scope),
    usuario: User = Depends(get_current_user),
) -> Response:
    """Revoca una confirmacion de legitimidad y vuelve a puntuar al remitente.

    Antes no habia vuelta atras: una confirmacion entraba y se quedaba para
    siempre, lo que es tan grave como el alta sin control. Si alguien confirmo
    por error -o si la confirmacion fue parte de un ataque- tiene que poder
    deshacerse, y los correos de ese remitente tienen que volver a puntuarse
    con la novedad del vinculo encendida.

    Lo revoca quien tiene el rol para decidir por terceros, o el autor sobre lo
    suyo: el que se equivoco puede arreglarlo sin pedirle permiso a nadie.

    No se borra la fila. Queda con su `revoked_at`, porque el registro de que
    alguien confirmo a un impostor es justamente la senal que sirve despues.
    """
    fila = scope.get(Feedback, feedback_id)
    if fila is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Esa respuesta no existe."
        )

    puede = (
        JERARQUIA_DE_ROLES.get(usuario.role, -1) >= JERARQUIA_DE_ROLES["administrador"]
        or fila.actor == usuario.email
    )
    if not puede:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo quien la hizo, o un administrador, puede darla de baja.",
        )

    if fila.revoked_at is None:
        fila.revoked_at = datetime.now()
        scope.add(
            AuditLog(
                actor=usuario.email,
                action="feedback:revocar",
                target=str(feedback_id),
                detail={"accion_original": fila.action, "alcance": fila.scope},
            )
        )
        scope.session.commit()

        mensaje = scope.get(Message, fila.message_pk)
        if mensaje is not None:
            reevaluar_remitente(scope, mensaje.sender_email)
            scope.session.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)
