"""Direct Meta and authenticated Make/N8N delivery; credentials never enter audit snapshots."""
import re
import hashlib
import json
from urllib.parse import urlsplit
import requests
import frappe

ASSET_FIELDS = ("waba_id", "dataset_id", "graph_version", "page_id")


def endpoint(destination, object_id, edge):
    if not re.fullmatch(r"v\d+\.0", destination.graph_version or ""):
        raise ValueError("Graph API version must look like v27.0")
    if not str(object_id or "").isdigit() or edge not in {"events", "dataset"}:
        raise ValueError("Invalid Meta asset or edge")
    return f"https://graph.facebook.com/{destination.graph_version}/{object_id}/{edge}"


def headers(destination):
    token = destination.get_password("access_token", raise_exception=False)
    if not token:
        raise ValueError("Missing destination access token")
    return {"Authorization": "Bearer " + token, "Content-Type": "application/json"}


def verification_result(status_code, body, expected_dataset):
    """Return actionable diagnostics without reflecting raw provider messages/tokens."""
    if not isinstance(body, dict):
        return False, f"Meta returned an unexpected response (HTTP {status_code})."
    error = body.get("error")
    if isinstance(error, dict) and error:
        code = error.get("code")
        prefix = f"Meta verification failed (HTTP {status_code}, code {code}). "
        if code == 190:
            return False, prefix + "Access token is invalid or expired. Replace it with a valid token and verify again."
        if code in (10, 200) or status_code == 403:
            return False, prefix + (
                "Token permission or WABA asset access is missing. Check "
                "whatsapp_business_management and whatsapp_business_manage_events, "
                "and assign this WABA to the token's system user. Dataset association was not checked."
            )
        if code == 100:
            return False, prefix + "Meta could not read the requested WABA dataset field. Check WABA ID, token asset access, and API version."
        return False, prefix + "Check the token's permissions and asset access in Meta Business Settings."
    if status_code != 200:
        return False, f"Meta dataset lookup failed (HTTP {status_code}). No association was verified."
    ids = set()
    if body.get("id"):
        ids.add(str(body["id"]))
    data = body.get("data")
    if isinstance(data, dict):
        if data.get("id"):
            ids.add(str(data["id"]))
    elif isinstance(data, list):
        ids.update(str(row["id"]) for row in data if isinstance(row, dict) and row.get("id"))
    if str(expected_dataset) in ids:
        return True, "WABA dataset verified"
    if ids:
        return False, "Dataset mismatch: Meta returned " + ", ".join(sorted(ids)) + "; configured dataset is " + str(expected_dataset) + "."
    return False, "Meta returned no associated dataset for this WABA. Set up its dataset association before verifying again."


def verify(destination):
    validate_delivery(destination)
    if is_webhook(destination):
        return True, "Webhook configuration checked locally. Run Send Test Event to verify Meta delivery."
    if destination.get("matching_policy") == "Prefer CTWA, allow hashed matching" or not destination.get("waba_id"):
        if destination.get("matching_policy") == "Prefer CTWA, allow hashed matching" and not str(destination.get("page_id") or "").isdigit():
            return False, "Page ID is required for hashed matching"
        # Read-only access check; no dataset creation or association mutation.
        url = endpoint(destination, destination.dataset_id, "events").removesuffix("/events")
        response = requests.get(url, params={"fields": "id"}, headers=headers(destination),
                                timeout=(10, 30), allow_redirects=False)
        try:
            body = response.json()
        except ValueError:
            return False, "Meta returned an unreadable dataset response"
        valid = (response.status_code == 200 and isinstance(body, dict)
                 and str(body.get("id")) == str(destination.dataset_id) and not body.get("error"))
        return valid, ("Dataset access verified; Page/WABA association and delivery require a test event"
                       if valid else "Dataset access could not be verified; check token and dataset access")
    response = requests.get(endpoint(destination, destination.waba_id, "dataset"),
                            headers=headers(destination), timeout=(10, 30), allow_redirects=False)
    try:
        body = response.json()
    except ValueError:
        return False, f"Meta returned an unreadable response (HTTP {response.status_code})."
    return verification_result(response.status_code, body, destination.dataset_id)


def classify(response):
    try:
        body = response.json()
    except ValueError:
        return "Unknown", {"http_status": response.status_code, "reason": "Unreadable Meta response"}
    if not isinstance(body, dict):
        return "Unknown", {"http_status": response.status_code}
    err = body.get("error") or {}
    if not isinstance(err, dict):
        return "Unknown", {"http_status": response.status_code}
    messages = body.get("messages") or []
    if not isinstance(messages, list):
        messages = [messages]
    invalid_session = any(isinstance(message, str) and "test_event_code" in message.lower()
                          and ("does not match" in message.lower() or "inactive" in message.lower())
                          for message in messages)
    info = {"warning_count": len(messages), "test_session_invalid": invalid_session,
            "warning_metadata_present": True,
            "http_status": response.status_code, "events_received": body.get("events_received"),
            "fbtrace_id": body.get("fbtrace_id") or err.get("fbtrace_id"),
            "error_code": err.get("code"), "error_subcode": err.get("error_subcode")}
    if 200 <= response.status_code < 300 and type(body.get("events_received")) is int and body.get("events_received") == 1 and not err:
        return "Meta Accepted", info
    if 400 <= response.status_code < 500 and err:
        return "Failed", info
    return "Unknown", info


def webhook_payload(destination, payload):
    """Attach credentials only at dispatch; never mutate the persisted event body."""
    validate_configuration(destination)
    token = headers(destination)["Authorization"].removeprefix("Bearer ")
    return dict(payload, meta={"dataset_id": destination.dataset_id,
                               "graph_version": destination.graph_version,
                               "access_token": token})


def send(destination, payload):
    if is_webhook(destination):
        payload = webhook_payload(destination, payload)
    if transport(destination) == "N8N":
        from capi.n8n_transport import send as send_n8n
        return send_n8n(destination, payload)
    if is_webhook(destination):
        return requests.post(webhook_url(destination), headers=make_headers(destination),
                             json=payload, timeout=(10, 70), allow_redirects=False)
    return requests.post(endpoint(destination, destination.dataset_id, "events"),
                         headers=headers(destination), json=payload,
                         timeout=(10, 30), allow_redirects=False)


CONFIG_FIELDS = ASSET_FIELDS + ("delivery_transport", "matching_policy", "content_name",
                               "test_event_code", "configuration_revision")


def transport(destination):
    value = destination.get("delivery_transport") or "Direct Meta"
    return {"Meta": "Direct Meta", "Make": "Make Webhook"}.get(value, value)


def is_webhook(destination):
    return transport(destination) in ("Make Webhook", "N8N")


def snapshot(destination):
    data = {key: destination.get(key) for key in CONFIG_FIELDS}
    data["delivery_transport"] = transport(destination)
    data["matching_policy"] = destination.get("matching_policy") or "CTWA required"
    data["configuration_revision"] = int(destination.get("configuration_revision") or 0)
    return data


def configuration_matches(destination, frozen):
    current = snapshot(destination)
    if "delivery_transport" not in frozen:
        # Pre-upgrade events may only continue on their original direct route.
        return (transport(destination) == "Direct Meta"
                and current["configuration_revision"] == 0
                and current["matching_policy"] == "CTWA required"
                and all(current[f] == frozen.get(f) for f in ASSET_FIELDS))
    return current == frozen


def fingerprint(destination):
    data = dict(snapshot(destination), receipt_contract_version=2)
    if is_webhook(destination):
        data["webhook_request_version"] = 2  # ERP-provided Meta connection envelope.
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def webhook_url(destination):
    url = destination.get_password("make_webhook_url", raise_exception=False) or ""
    parsed = urlsplit(url)
    # Fixed public Make host family, no arbitrary hosts, ports, query, or redirects.
    if (parsed.scheme != "https" or not re.fullmatch(r"hook(?:\.[a-z]{2}\d+)?\.make\.com", parsed.netloc)
            or not re.fullmatch(r"/[A-Za-z0-9_-]{20,128}", parsed.path)
            or parsed.query or parsed.fragment):
        raise ValueError("Use a valid HTTPS Make custom webhook URL without query parameters")
    return url


def make_headers(destination):
    secret = destination.get_password("make_api_key", raise_exception=False) or ""
    if not secret:
        return {"Content-Type": "application/json"}
    if len(secret) > 512 or any(ord(c) < 33 or ord(c) > 126 for c in secret):
        raise ValueError("Make API key must contain 1-512 printable ASCII characters without spaces")
    return {"Content-Type": "application/json", "x-make-apikey": secret}


def validate_configuration(destination):
    """Validate public fields independently of credentials and transport endpoints."""
    dataset = destination.get("dataset_id")
    if not str(dataset or "").isdigit():
        raise ValueError("Dataset ID is required and must contain digits only")
    for field, label in (("page_id", "Page ID"), ("waba_id", "WABA ID")):
        if destination.get(field) and not str(destination.get(field)).isdigit():
            raise ValueError(label + " must contain digits only")
    if not destination.get("page_id"):
        raise ValueError("Page ID is required")
    endpoint(destination, destination.dataset_id, "events")
    if transport(destination) == "Direct Meta":
        if destination.get("waba_id"):
            endpoint(destination, destination.waba_id, "dataset")
    elif not is_webhook(destination):
        raise ValueError("Unsupported delivery transport")


def validate_delivery(destination):
    validate_configuration(destination)
    headers(destination)
    if transport(destination) == "N8N":
        from capi.n8n_transport import validate
        validate(destination)
    elif is_webhook(destination):
        webhook_url(destination)
        make_headers(destination)
    elif transport(destination) == "Direct Meta":
        headers(destination)
    else:
        raise ValueError("Unsupported delivery transport")


def classify_delivery(destination, payload, response):
    if not is_webhook(destination):
        return classify(response)
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict) or "meta_response" not in body:
        if 200 <= response.status_code < 300:
            return "Webhook Accepted", {"http_status": response.status_code,
                                        "reason": "Webhook receipt only; Meta delivery is unconfirmed"}
        return "Unknown", {"http_status": response.status_code,
                           "reason": "No correlated Meta result; reconcile the webhook execution"}
    expected_event = payload["data"][0].get("event_id")
    expected_dataset = destination.get("dataset_id")
    if (not expected_event or body.get("event_id") != expected_event
            or (expected_dataset and str(body.get("dataset_id")) != str(expected_dataset))):
        return "Unknown", {"http_status": response.status_code, "reason": "Webhook receipt identity mismatch"}
    code = body.get("meta_http_status")
    if type(code) is not int or not 100 <= code <= 599:
        return "Unknown", {"reason": "Missing valid Meta HTTP status"}
    meta_body = body["meta_response"]
    # The bundled Make template emits sanitized error codes outside meta_response.
    error_code = body.get("meta_error_code")
    if error_code is not None and (type(error_code) is not int or error_code < 0):
        return "Unknown", {"reason": "Malformed webhook error code"}
    if error_code and isinstance(meta_body, dict):
        meta_body = dict(meta_body, error={"code": error_code,
                                         "error_subcode": body.get("meta_error_subcode")})
    class MetaResponse:
        status_code = code
        def json(self):
            return meta_body
    status, info = classify(MetaResponse())
    if not 200 <= response.status_code < 300 and status == "Meta Accepted":
        return "Unknown", {"reason": "Conflicting webhook and Meta response statuses"}
    # A sanitized Webhook receipt may carry a count rather than raw messages.
    # Missing metadata confirms receipt but cannot establish a clean test result.
    if isinstance(meta_body, dict):
        count = body.get("meta_warning_count")
        if count is not None:
            if type(count) is not int or count < 0:
                return "Unknown", {"reason": "Malformed webhook warning count"}
            info["warning_count"] = max(info.get("warning_count", 0), count)
        info["warning_metadata_present"] = "messages" in meta_body or count is not None
    info["webhook_http_status"] = response.status_code
    info["dataset_cross_checked"] = bool(expected_dataset)
    reported_dataset = body.get("dataset_id")
    if str(reported_dataset or "").isdigit():
        info["reported_dataset_id"] = str(reported_dataset)
    return status, info



def test_receipt_result(status, info):
    """Receipt is not proof of a valid test session. Never store raw Meta messages."""
    if status != "Meta Accepted":
        return False, "Test result: " + status
    if info.get("test_session_invalid"):
        return False, "Meta received the event but the test session is invalid. Open the matching dataset/action source Test Events session and use its current code."
    if info.get("warning_count"):
        return False, "Meta received the event with warnings. Review the Meta response in your webhook workflow before verifying again."
    if not info.get("warning_metadata_present"):
        return False, "Meta receipt confirmed, but The webhook omitted warning metadata. Return meta_response.messages or meta_warning_count, then repeat the test."
    return True, "Meta confirmed test receipt without reported warnings; confirm visibility in Events Manager."
