from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    version: str
    config_source: str
    inputs_source: str


class ReadyResponse(BaseModel):
    status: str
    config_version: str


class VersionResponse(BaseModel):
    version: str
