from pathlib import Path
def test_no_false_validator_or_numeric_default():
    s=Path("main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js").read_text()
    assert "&& false" not in s.split("formInvalid")[1][:800]
    assert "numericDefault" not in s
    assert "checkSchema(schema,parsed,k)" in s
