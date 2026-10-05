"""Where the phone app asks whether its JavaScript is current.

PUBLIC AND CARRYING NOTHING. No session, no pharmacy, no patient. It answers
the same thing to every handset on a given platform and runtime version,
because what it hands back is the application's own code, which is already
public in the repository. Nothing here reads the database at all.

It is deliberately the ONLY route in this service that is allowed to be asked
by an app that has not signed in, besides the sign in doors themselves: an app
that cannot be fixed until somebody signs into it is an app that cannot be
fixed.
"""
from __future__ import annotations

from fastapi import APIRouter, Header, Response

from ..services import app_updates

router = APIRouter(prefix="/api/updates", tags=["app updates"])


@router.get("/manifest")
def manifest(
    response: Response,
    expo_platform: str = Header(default="", alias="expo-platform"),
    expo_runtime_version: str = Header(default="",
                                       alias="expo-runtime-version"),
    expo_current_update_id: str = Header(default="",
                                         alias="expo-current-update-id"),
    expo_protocol_version: str = Header(default="",
                                        alias="expo-protocol-version"),
) -> Response:
    """What JavaScript this handset should be running.

    A 204 means "you are current, or there is nothing for you", which is the
    answer the client is happiest with: it keeps the bundle it has and says
    nothing to the person holding the phone.
    """
    # Echoed back because the client checks it, and sent on every path
    # including the empty one.
    headers = {
        "expo-protocol-version": app_updates.PROTOCOL,
        "expo-sfv-version": "0",
        "cache-control": "private, max-age=0",
    }

    try:
        said = app_updates.manifest_for(
            platform=(expo_platform or "android").lower(),
            runtime_version=expo_runtime_version,
            current_update_id=expo_current_update_id,
        )
    except app_updates.NoUpdate:
        # NOT an error. A handset that is already current asks this on every
        # launch, for ever, and a 404 in a log every time somebody opens the
        # app is a log nobody reads.
        return Response(status_code=204, headers=headers)

    import json as _json
    return Response(content=_json.dumps(said),
                    media_type="application/json",
                    headers=headers)
