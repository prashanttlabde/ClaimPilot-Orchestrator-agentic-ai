"""PII masking: each class is masked, tokens are stable, and unmask round-trips."""
from api.tools.pii import Masker, contains_pii, mask, unmask


def test_masks_each_pii_class():
    text = ("PAN ABCDE1234F, id 1234 5678 9012, phone +91 98765 43210, mail a.b@example.com, "
            "acct 123456789012345")
    out, mapping = mask(text)
    for raw in ("ABCDE1234F", "1234 5678 9012", "98765 43210", "a.b@example.com", "123456789012345"):
        assert raw not in out
    assert {t.split("_")[0] for t in mapping} == {"<PAN", "<ID", "<PHONE", "<EMAIL", "<ACCT"}


def test_roundtrip_and_stable_tokens():
    out, mapping = mask("PAN ABCDE1234F again ABCDE1234F and 9876543210")
    assert out.count("<PAN_1>") == 2 and "<PHONE_1>" in out
    assert unmask(out, mapping) == "PAN ABCDE1234F again ABCDE1234F and 9876543210"


def test_business_text_is_untouched():
    t = "Policy HI-1001 admission 04 Dec 2026 total 53,250 room 4,000 x 3"
    assert mask(t)[0] == t


def test_masker_keeps_numbering_across_calls():
    m = Masker()
    a, b = m.mask("ABCDE1234F"), m.mask("FGHIJ5678K")
    assert (a, b) == ("<PAN_1>", "<PAN_2>")


def test_contains_pii_ignores_tokens():
    assert contains_pii("call 9876543210") and not contains_pii("call <PHONE_1>")
