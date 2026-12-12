from src.routers import tiktok
from src.services import cm_tenant


def test_tiktok_router_reexports_tenant_helpers():
    assert tiktok._tenant is cm_tenant.tenant
    assert tiktok._tenant_of is cm_tenant.tenant_of
    assert tiktok.Tenant is cm_tenant.Tenant
