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


def test_coklu_hesap_sifreler_ayri_kalir(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "a")
    st.save_credentials("26900002", "b")
    assert kr.d[(KEYRING_SERVICE, "26900001")] == "a"          # ikinci hesap eklenince birincinin sifresi silinmez
    assert st.load_credentials() == ("26900002", "b")          # son eklenen etkin
    st.set_active("26900001")
    assert st.load_credentials() == ("26900001", "a")
    st.set_account_name("26900001", "ADA LOVELACE")
    assert [(x["username"], x["name"], x["active"]) for x in st.list_accounts()] == [
        ("26900001", "ADA LOVELACE", True), ("26900002", "", False)]


def test_hesap_kaldir_digerleri_kalir(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "a")
    st.save_credentials("26900002", "b")
    st.remove_account("26900002")                               # etkin hesap kaldirildi
    assert st.load_credentials() == ("", "")
    assert (KEYRING_SERVICE, "26900002") not in kr.d and kr.d[(KEYRING_SERVICE, "26900001")] == "a"
    st.set_active("26900001")
    assert st.load_credentials() == ("26900001", "a")


def test_eski_tek_hesap_dosyasi_tasinir(tmp_path):
    kr = FakeKeyring()
    kr.d[(KEYRING_SERVICE, "26900001")] = "a"
    st = SecureStorage(str(tmp_path), kr)
    st._write(st.ACCOUNT, {"username": "26900001"})
    assert st.load_credentials() == ("26900001", "a")
    assert not os.path.exists(st._path(st.ACCOUNT)) and os.path.exists(st._path(st.ACCOUNTS))


def test_hepsini_unut(tmp_path):
    kr = FakeKeyring()
    st = SecureStorage(str(tmp_path), kr)
    st.save_credentials("26900001", "a")
    st.save_credentials("26900002", "b")
    st.forget_all()
    assert kr.d == {} and st.list_accounts() == [] and st.load_credentials() == ("", "")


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
