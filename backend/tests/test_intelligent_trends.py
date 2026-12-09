from app.services.intelligent_trends import disk_forecast
from app.services.orders_observation import digest

def test_forecast():
    assert disk_forecast([(0,10),(1800,9),(3600,8)])==14400
    assert disk_forecast([(0,10),(1800,11),(3600,8)]) is None
def test_schema_digest_stable():
    assert digest([{"a":1,"b":2}])==digest([{"b":2,"a":1}])
