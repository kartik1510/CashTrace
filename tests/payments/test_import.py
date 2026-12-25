import pytest
from sqlalchemy import text

from app.core.csv_import import CsvImportError
from app.payments.importer import import_statement
from tests.support import data_file

HEADER = "account_no,value_date,bank_ref,narration,credit,balance\n"


def payments(db):
    return db.scalar(text("SELECT count(*) FROM bank_transaction"))


def test_same_line_in_another_file_is_stored_once(db):
    import_statement(db, "statement.csv", data_file("statement.csv"))
    second = (
        HEADER
        + "001,2026-12-01,R1,NEFT ASHA TRADERS INV-1041 INV-1042,75600.00,175600.00\n"
        + "001,2026-12-04,R4,NEFT NEW,100.00,177380.00\n"
    ).encode()
    result = import_statement(db, "second.csv", second)
    assert (result.added, result.skipped) == (1, 1)
    assert payments(db) == 4


def test_row_without_bank_ref_gets_a_stable_key(db):
    import_statement(db, "statement.csv", data_file("statement.csv"))
    again = (HEADER + "001,2026-12-03,,UPI UNKNOWN,500.00,177280.00\n").encode()
    result = import_statement(db, "again.csv", again)
    assert (result.added, result.skipped) == (0, 1)


def test_same_bank_ref_with_another_note_is_refused(db):
    import_statement(db, "statement.csv", data_file("statement.csv"))
    changed = (HEADER + "001,2026-12-02,R2,SOMEONE ELSE ENTIRELY,1180.00,176780.00\n").encode()
    with pytest.raises(CsvImportError) as error:
        import_statement(db, "changed.csv", changed)
    assert error.value.line == 2
