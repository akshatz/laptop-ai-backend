"""file_text.py: the text of uploaded files."""


def test_html_is_read_without_tags_scripts_or_styles(client):
    import file_text

    page = (b"<html><head><title>Fees</title><style>p{color:red}</style></head><body><script>var a = 1;</script>"
            b"<h1>School fees</h1><p>Due in\n   <b>June</b> &amp; December</p>"
            b"<table><tr><th>Class</th><th>Fee</th></tr><tr><td>5</td><td>900</td></tr></table></body></html>")
    assert file_text.extract_text("fees.html", page) == (
        "Fees\nSchool fees\nDue in June & December\nClass | Fee\n5 | 900")
