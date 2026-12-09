from app.services.intelligent_guardian import drift, fingerprint, classify
from app.services.checkpoint_integrity import Evidence, compare

def test_drift():
    assert drift({"a":"x","b":"y"},{"a":"z","c":"w"})==[{"channel":"a","state":"changed"},{"channel":"b","state":"unapproved"},{"channel":"c","state":"missing_channel"}]

def test_fingerprint_stable():
    assert fingerprint({"a":1,"b":2})==fingerprint({"b":2,"a":1})

def test_unapproved_not_failure():
    assert classify("ON","ON",1,"unapproved")==["configuration_unverified"]

def test_unaligned_not_match():
    e=Evidence("f","u","g",1,"s","i")
    assert compare(e,e)["status"]=="unverified"

def test_aggregate_only():
    e=Evidence("f","u","g",1,"s","i",True)
    r=compare(e,e)
    assert r["status"]=="aggregate_match" and not r["row_content_verified"]
