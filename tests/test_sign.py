from marketbell_data.sign import new_key, public_key, sign, verify


def test_signature_checks_out_and_catches_any_change():
    key, pub = new_key()
    assert public_key(key) == pub
    data = b'{"schema":1}'
    sig = sign(data, key)
    assert verify(data, sig, pub)
    assert not verify(b'{"schema":2}', sig, pub)
    assert not verify(data, sig, new_key()[1])
    assert not verify(data, "not base64!", pub)
