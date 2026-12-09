from app.services.intelligent_metrics import rates, counter_delta

def snapshot(uptime=100, thread=12, received=100, state="ON", value=10):
    return {"server":"server-a","uptime":uptime,
            "receivers":[{"channel":"clinic","thread_id":thread,"state":state,"received":received}],
            "workers":[{"channel":"clinic","worker":1,"thread_id":22,"state":"ON","metric":m,"value":value}
                       for m in ("Handler_write","Handler_update","Handler_delete")]}

def test_valid_rate():
    result=rates(snapshot(),snapshot(uptime=115,received=400,value=15),15)[0]
    assert result["received_bytes"]==300
    assert result["bytes_per_second"]==20
    assert result["handler_operations_per_second"]==1

def test_idle_is_zero():
    assert rates(snapshot(),snapshot(uptime=115),15)[0]["bytes_per_second"]==0

def test_reset_is_unknown():
    assert rates(snapshot(),snapshot(uptime=115,received=1),15)[0]["bytes_per_second"] is None

def test_reconnect_is_unknown():
    assert rates(snapshot(),snapshot(uptime=115,thread=13),15)[0]["bytes_per_second"] is None

def test_disconnect_is_unknown():
    assert rates(snapshot(),snapshot(uptime=115,state="CONNECTING"),15)[0]["bytes_per_second"] is None

def test_restart_invalidates_all():
    r=rates(snapshot(),snapshot(uptime=2,received=300,value=20),15)[0]
    assert r["bytes_per_second"] is None
    assert r["handler_operations_per_second"] is None

def test_missing_worker_is_unknown():
    current=snapshot(uptime=115,value=20)
    current["workers"].pop()
    assert rates(snapshot(),current,15)[0]["handler_operations"] is None

def test_first_sample_is_unknown():
    assert rates(None,snapshot(),15)[0]["received_bytes"] is None
