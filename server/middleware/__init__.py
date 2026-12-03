from starlette.requests import Request

LIVENESS_PATHS = ("/health", "/api/health")


def request_path(request: Request) -> str:
    path = request.scope["path"]
    root = request.scope.get("root_path", "")
    if path == root or path.startswith(root + "/"):
        return path[len(root):]
    return path
