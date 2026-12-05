from src.routers import tiktok
from src.services import cm_tenant


def test_tiktok_router_reexports_tenant_helpers():
    assert tiktok._tenant is cm_tenant.tenant
    assert tiktok._tenant_of is cm_tenant.tenant_of
    assert tiktok.Tenant is cm_tenant.Tenant
    assert tiktok._drawer is cm_tenant.drawer
    assert tiktok._team_drawer is cm_tenant.team_drawer
    assert tiktok._team_tenant is cm_tenant.team_tenant
    assert tiktok.NOT_FOUND_SPACE == cm_tenant.NOT_FOUND_SPACE
