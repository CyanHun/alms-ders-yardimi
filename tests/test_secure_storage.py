import os

from desktop.secure_storage import KEYRING_SERVICE, SecureStorage


class FakeKeyring:
    def __init__(self):
        self.d = {}

    def get_password(self, svc, user):
        return self.d.get((svc, user))

    def set_password(self, svc, user, pw):
        self.d[(svc, user)] = pw

    def delete_password(self, svc, user):
        self.d.pop((svc, user), None)


def test_sifre_dosyaya_yazilmaz_kasaya_yazilir(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "cokGizli!42")
    assert kr.d[(KEYRING_SERVICE, "26900001")] == "cokGizli!42"
    for root, _, files in os.walk(tmp_path):
        for f in files:
            assert "cokGizli!42" not in open(os.path.join(root, f), encoding="utf-8").read()
    assert SecureStorage(str(tmp_path), kr).load_credentials() == ("26900001", "cokGizli!42")


def test_hesap_degisince_eski_sifre_silinir(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "a")
    st.save_credentials("26900002", "b")
    assert (KEYRING_SERVICE, "26900001") not in kr.d
    assert st.load_credentials() == ("26900002", "b")


def test_unut(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "a")
    st.forget_credentials()
    assert kr.d == {} and st.load_credentials() == ("", "")


def test_kasa_hatasi_bos_sifre(tmp_path):
    class Broken(FakeKeyring):
        def get_password(self, svc, user):
            raise RuntimeError("kasa kilitli")
    st = SecureStorage(str(tmp_path), Broken())
    st._write(st.ACCOUNT, {"username": "26900001"})
    assert st.load_credentials() == ("26900001", "")
