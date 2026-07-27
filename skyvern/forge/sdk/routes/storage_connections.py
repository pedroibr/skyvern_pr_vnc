from fastapi import Depends, Path, Response, status

from skyvern.forge.sdk.routes.routers import base_router
from skyvern.forge.sdk.schemas.organizations import Organization
from skyvern.forge.sdk.services import org_auth_service
from skyvern.schemas.storage_connections import (
    CreateStorageConnectionRequest,
    StorageConnectionResponse,
    TestStorageConnectionResponse,
    UpdateStorageConnectionRequest,
)
from skyvern.services.storage_connection_service import storage_connection_service


@base_router.post(
    "/storage_connections",
    response_model=StorageConnectionResponse,
    tags=["Storage Connections"],
    summary="Connect an S3-compatible bucket",
)
async def create_storage_connection(
    request: CreateStorageConnectionRequest,
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> StorageConnectionResponse:
    return await storage_connection_service.create_connection(
        organization_id=current_org.organization_id,
        request=request,
    )


@base_router.get(
    "/storage_connections",
    response_model=list[StorageConnectionResponse],
    tags=["Storage Connections"],
    summary="List connected buckets",
)
async def list_storage_connections(
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> list[StorageConnectionResponse]:
    return await storage_connection_service.list_connections(organization_id=current_org.organization_id)


@base_router.get(
    "/storage_connections/{storage_connection_id}",
    response_model=StorageConnectionResponse,
    tags=["Storage Connections"],
    summary="Get a connected bucket",
)
async def get_storage_connection(
    storage_connection_id: str = Path(..., description="Storage connection ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> StorageConnectionResponse:
    return await storage_connection_service.get_connection(
        organization_id=current_org.organization_id,
        storage_connection_id=storage_connection_id,
    )


@base_router.patch(
    "/storage_connections/{storage_connection_id}",
    response_model=StorageConnectionResponse,
    tags=["Storage Connections"],
    summary="Update a connected bucket",
)
async def update_storage_connection(
    request: UpdateStorageConnectionRequest,
    storage_connection_id: str = Path(..., description="Storage connection ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> StorageConnectionResponse:
    return await storage_connection_service.update_connection(
        organization_id=current_org.organization_id,
        storage_connection_id=storage_connection_id,
        request=request,
    )


@base_router.delete(
    "/storage_connections/{storage_connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Storage Connections"],
    summary="Delete an unused bucket connection",
)
async def delete_storage_connection(
    storage_connection_id: str = Path(..., description="Storage connection ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> Response:
    await storage_connection_service.delete_connection(
        organization_id=current_org.organization_id,
        storage_connection_id=storage_connection_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@base_router.post(
    "/storage_connections/{storage_connection_id}/test",
    response_model=TestStorageConnectionResponse,
    tags=["Storage Connections"],
    summary="Test access to a connected bucket",
)
async def test_storage_connection(
    storage_connection_id: str = Path(..., description="Storage connection ID."),
    current_org: Organization = Depends(org_auth_service.get_current_org),
) -> TestStorageConnectionResponse:
    return await storage_connection_service.test_connection(
        organization_id=current_org.organization_id,
        storage_connection_id=storage_connection_id,
    )
