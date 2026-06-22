"""
Adaptive Card builder for Microsoft Teams approval requests.

Implements Requirements 5.1, 5.2, 5.3.
"""

from shared.models.request import Request, RequestType


# Human-readable labels for request types
_TYPE_LABELS = {
    RequestType.CREATE_PROJECT: "Criar Projeto",
    RequestType.CREATE_REPO: "Criar Repositório",
    RequestType.GRANT_ACCESS: "Liberar Acesso",
    RequestType.REVOKE_ACCESS: "Revogar Acesso",
}


def build_approval_card(request: Request, callback_base_url: str) -> dict:
    """
    Build an Adaptive Card for an approval request.

    The card displays:
      - Request type and protocol number
      - Requester name and email
      - Request parameters (project name, team, etc.)
      - Approve and Reject buttons with webhook callbacks

    Implements Requirements 5.2 and 5.3.
    """
    type_label = _TYPE_LABELS.get(request.request_type, request.request_type.value)

    # Build facts from parameters
    facts = [
        {"title": "Protocolo", "value": request.protocol_number},
        {"title": "Tipo", "value": type_label},
        {"title": "Solicitante", "value": f"{request.requester_name} ({request.requester_email})"},
        {"title": "Data", "value": request.created_at},
    ]

    params = request.parameters
    if params.project_name:
        facts.append({"title": "Projeto", "value": params.project_name})
    if params.team:
        facts.append({"title": "Time", "value": params.team})
    if params.project_type:
        facts.append({"title": "Tipo de Projeto", "value": params.project_type})
    if params.target_user_email:
        facts.append({"title": "Usuário Alvo", "value": params.target_user_email})
    if params.access_level:
        facts.append({"title": "Nível de Acesso", "value": params.access_level})
    if params.aws_account_id:
        facts.append({"title": "Conta AWS", "value": params.aws_account_id})

    # Callback URLs
    approve_url = f"{callback_base_url}/approval/callback/{request.protocol_number}/approve"
    reject_url = f"{callback_base_url}/approval/callback/{request.protocol_number}/reject"

    card = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {
                "type": "TextBlock",
                "text": f"📋 Solicitação DevOps: {type_label}",
                "weight": "Bolder",
                "size": "Medium",
                "wrap": True,
            },
            {
                "type": "TextBlock",
                "text": f"Protocolo: **{request.protocol_number}**",
                "wrap": True,
                "spacing": "Small",
            },
            {"type": "FactSet", "facts": facts},
            {
                "type": "TextBlock",
                "text": "⏰ Expira em 24 horas",
                "isSubtle": True,
                "spacing": "Medium",
                "wrap": True,
            },
        ],
        "actions": [
            {
                "type": "Action.Http",
                "title": "✅ Aprovar",
                "method": "POST",
                "url": approve_url,
                "style": "positive",
                "body": '{"action": "approve"}',
            },
            {
                "type": "Action.Http",
                "title": "❌ Rejeitar",
                "method": "POST",
                "url": reject_url,
                "style": "destructive",
                "body": '{"action": "reject"}',
            },
        ],
    }

    return card
