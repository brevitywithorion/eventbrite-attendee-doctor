import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime

sys.path.insert(0, os.path.join(
    os.path.dirname(__file__), ".."))

import eventbrite_attendee_doctor as doctor

AS_OF = datetime(2026, 12, 22)
HEADER = ("Order #,Attendee #,Order Date,Event Name,"
          "Event Start,Event End,Attendee First Name,"
          "Attendee Last Name,Attendee Email,Buyer Email,"
          "Ticket Type,Ticket Price,Quantity,"
          "Attendee Status,Checked In,Checked In Date,"
          "Phone,What is your dietary requirement?")


def row(order="1", attendee="1", date="2026-12-01 10:00",
        first="Maya", last="Chen",
        email="maya@acme.example", buyer=None,
        ticket="General Admission", price="25",
        quantity="1", status="Attending", checked="Yes",
        checked_date="2026-12-20 09:05",
        phone="+1 555 010 1001", answer="None",
        start="2026-12-20 09:00", end="2026-12-20 17:00"):
    buyer = email if buyer is None else buyer
    return ",".join([
        order, attendee, date, "Winter Makers Fair",
        start, end, first, last, email, buyer, ticket,
        price, quantity, status, checked, checked_date,
        phone, answer])


def run_audit(text, opts=None):
    opts = opts or doctor.default_opts()
    with tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False) as handle:
        handle.write(text)
        path = handle.name
    try:
        attendees, parse_findings, present, rows = \
            doctor.parse_csv(path, opts)
    finally:
        os.unlink(path)
    findings = parse_findings + doctor.audit(
        attendees, present, AS_OF, opts)
    return attendees, findings, present, rows


def codes(findings):
    return [f.code for f in findings]


def audit_rows(rows, opts=None, header=HEADER):
    return run_audit(header + "\n" + "\n".join(rows) + "\n",
                     opts)


class ParsingTests(unittest.TestCase):
    def test_clean_single_row_no_findings(self):
        _, findings, _, _ = audit_rows([row()])
        self.assertEqual(findings, [])

    def test_header_aliases_and_folding(self):
        text = ("order_id,EMAIL,Ticket,price\n"
                "7,maya@acme.example,General Admission,25\n")
        attendees, findings, present, _ = run_audit(text)
        self.assertEqual(attendees[0]["order_id"], "7")
        self.assertEqual(attendees[0]["email"],
                         "maya@acme.example")
        self.assertIn("ticket_type", present)
        self.assertEqual(codes(findings), [])

    def test_rejects_file_without_key_columns(self):
        with self.assertRaises(doctor.InputError):
            run_audit("Foo,Bar\n1,2\n")

    def test_empty_file_rejected(self):
        with self.assertRaises(doctor.InputError):
            run_audit("   \n")

    def test_missing_file_rejected(self):
        with self.assertRaises(doctor.InputError):
            doctor.parse_csv("/no/such/file.csv")

    def test_malformed_row_flagged_and_skipped(self):
        attendees, findings, _, rows = audit_rows(
            [row(), "broken,row"])
        self.assertEqual(rows, 2)
        self.assertEqual(len(attendees), 1)
        self.assertIn("malformed_row", codes(findings))

    def test_blank_rows_skipped(self):
        attendees, _, _, rows = audit_rows([row(), ""])
        self.assertEqual((rows, len(attendees)), (1, 1))

    def test_money_parsing(self):
        self.assertEqual(doctor.parse_money("$1,250.50"),
                         1250.50)
        self.assertEqual(doctor.parse_money("Free"), 0.0)
        self.assertEqual(doctor.parse_money("(25)"), -25.0)
        self.assertEqual(doctor.parse_money("USD 40"), 40.0)
        self.assertIsNone(doctor.parse_money(""))
        self.assertEqual(doctor.parse_money("lots"),
                         "invalid")

    def test_date_parsing_forms(self):
        self.assertEqual(
            doctor.parse_date("2026-12-20 09:00"),
            datetime(2026, 12, 20, 9, 0))
        self.assertEqual(
            doctor.parse_date("12/20/2026 9:00 AM"),
            datetime(2026, 12, 20, 9, 0))
        self.assertEqual(
            doctor.parse_date("2026-12-20T09:00:00Z"),
            datetime(2026, 12, 20, 9, 0))
        self.assertEqual(
            doctor.parse_date(
                "2026-12-20T14:00:00+05:00"),
            datetime(2026, 12, 20, 9, 0))
        self.assertIsNone(doctor.parse_date("not a date"))
        self.assertIsNone(doctor.parse_date(""))

    def test_invalid_date_flagged(self):
        _, findings, _, _ = audit_rows(
            [row(date="not-a-date")])
        self.assertIn("invalid_date", codes(findings))

    def test_invalid_price_flagged(self):
        _, findings, _, _ = audit_rows([row(price="lots")])
        self.assertIn("invalid_price", codes(findings))

    def test_invalid_quantity_flagged(self):
        _, findings, _, _ = audit_rows(
            [row(quantity="several")])
        self.assertIn("invalid_quantity", codes(findings))

    def test_invalid_checked_in_flag(self):
        _, findings, _, _ = audit_rows(
            [row(checked="perhaps")])
        self.assertIn("invalid_checked_in", codes(findings))

    def test_unknown_status_warns_and_treats_live(self):
        attendees, findings, _, _ = audit_rows(
            [row(status="Maybe")])
        self.assertIn("unknown_status", codes(findings))
        self.assertTrue(attendees[0]["live"])

    def test_status_aliases(self):
        self.assertEqual(
            doctor.normalize_status("Cancelled"), "canceled")
        self.assertEqual(
            doctor.normalize_status("Checked In"),
            "checked-in")
        self.assertEqual(
            doctor.normalize_status(""), "attending")
        self.assertIsNone(doctor.normalize_status("Maybe"))

    def test_question_columns_detected(self):
        _, findings, present, _ = audit_rows(
            [row(answer="")])
        self.assertIn("custom_questions", present)
        self.assertIn("missing_answer", codes(findings))

    def test_forced_question_column(self):
        opts = doctor.default_opts()
        opts["question_columns"] = ("Meal choice",)
        text = ("Order #,Attendee Email,Meal choice\n"
                "1,maya@acme.example,\n")
        _, findings, _, _ = run_audit(text, opts)
        self.assertIn("missing_answer", codes(findings))

    def test_email_validation(self):
        self.assertTrue(doctor.valid_email("a@b.example"))
        self.assertFalse(doctor.valid_email("a-at-b.example"))
        self.assertFalse(doctor.valid_email("a@b"))
        self.assertFalse(doctor.valid_email(""))

    def test_typo_domain(self):
        self.assertEqual(doctor.typo_domain("gmial.com"),
                         "gmail.com")
        self.assertIsNone(doctor.typo_domain("gmail.com"))
        self.assertIsNone(doctor.typo_domain("mail.com"))
        self.assertIsNone(
            doctor.typo_domain("acme.example"))


class IdentityTests(unittest.TestCase):
    def test_missing_email_error(self):
        _, findings, _, _ = audit_rows([row(email="",
                                            buyer="b@x.example")])
        self.assertIn("missing_email", codes(findings))

    def test_invalid_email_error(self):
        _, findings, _, _ = audit_rows(
            [row(email="maya-at-acme.example")])
        self.assertIn("invalid_email", codes(findings))

    def test_invalid_buyer_email_error(self):
        _, findings, _, _ = audit_rows(
            [row(buyer="not-an-email")])
        self.assertIn("invalid_buyer_email",
                      codes(findings))

    def test_missing_name_error(self):
        _, findings, _, _ = audit_rows(
            [row(first="", last="")])
        self.assertIn("missing_name", codes(findings))

    def test_placeholder_name_warning(self):
        _, findings, _, _ = audit_rows(
            [row(first="Guest", last="")])
        self.assertIn("placeholder_name", codes(findings))

    def test_disposable_email_warning(self):
        _, findings, _, _ = audit_rows(
            [row(email="maya@mailinator.com")])
        self.assertIn("disposable_email", codes(findings))

    def test_typo_email_warning(self):
        _, findings, _, _ = audit_rows(
            [row(email="maya@gmial.com")])
        self.assertIn("typo_email", codes(findings))

    def test_role_email_warning(self):
        _, findings, _, _ = audit_rows(
            [row(email="info@acme.example")])
        self.assertIn("role_email", codes(findings))

    def test_dead_attendee_email_not_warned(self):
        _, findings, _, _ = audit_rows([row(
            email="maya@mailinator.com", status="Refunded",
            checked="No", checked_date="")])
        self.assertNotIn("disposable_email",
                         codes(findings))
        self.assertIn("dead_ticket_listed",
                      codes(findings))

    def test_missing_phone_warning(self):
        _, findings, _, _ = audit_rows([row(phone="")])
        self.assertIn("missing_phone", codes(findings))

    def test_short_phone_warning(self):
        _, findings, _, _ = audit_rows([row(phone="123")])
        self.assertIn("invalid_phone", codes(findings))

    def test_absent_phone_column_switches_check_off(self):
        text = ("Order #,Attendee Email\n"
                "1,maya@acme.example\n")
        _, findings, _, _ = run_audit(text)
        self.assertNotIn("missing_phone", codes(findings))


class StatusTests(unittest.TestCase):
    def test_refunded_checked_in_error(self):
        _, findings, _, _ = audit_rows(
            [row(status="Refunded")])
        self.assertIn("checked_in_dead_ticket",
                      codes(findings))

    def test_canceled_checked_in_error(self):
        _, findings, _, _ = audit_rows(
            [row(status="Canceled")])
        self.assertIn("checked_in_dead_ticket",
                      codes(findings))

    def test_refunded_not_checked_in_warning_only(self):
        _, findings, _, _ = audit_rows([row(
            status="Refunded", checked="No",
            checked_date="")])
        self.assertIn("dead_ticket_listed",
                      codes(findings))
        self.assertEqual(
            [f for f in findings
             if f.severity == "error"], [])

    def test_no_show_checked_in_error(self):
        _, findings, _, _ = audit_rows(
            [row(status="No-show")])
        self.assertIn("no_show_checked_in",
                      codes(findings))

    def test_attended_flag_contradiction(self):
        _, findings, _, _ = audit_rows([row(
            status="Attended", checked="No",
            checked_date="")])
        self.assertIn("attended_not_checked_in",
                      codes(findings))

    def test_checked_in_before_event_warning(self):
        _, findings, _, _ = audit_rows([row(
            start="2027-01-15 09:00",
            end="2027-01-15 17:00",
            checked_date="")])
        self.assertIn("checked_in_before_event",
                      codes(findings))

    def test_waitlisted_not_live(self):
        attendees, findings, _, _ = audit_rows([row(
            status="Waitlisted", checked="No",
            checked_date="")])
        self.assertFalse(attendees[0]["live"])
        self.assertNotIn("dead_ticket_listed",
                         codes(findings))

    def test_refund_column_marks_dead(self):
        text = ("Order #,Attendee Email,Refunded,"
                "Checked In\n"
                "1,maya@acme.example,Yes,Yes\n")
        _, findings, _, _ = run_audit(text)
        self.assertIn("checked_in_dead_ticket",
                      codes(findings))


class TimingTests(unittest.TestCase):
    def test_registered_after_event_end_error(self):
        _, findings, _, _ = audit_rows(
            [row(date="2026-12-20 18:30", checked="No",
                 checked_date="")])
        self.assertIn("registered_after_event",
                      codes(findings))

    def test_late_registration_warning(self):
        _, findings, _, _ = audit_rows(
            [row(date="2026-12-20 10:30",
                 checked_date="2026-12-20 10:40")])
        self.assertIn("late_registration", codes(findings))

    def test_late_grace_hours_silences(self):
        opts = doctor.default_opts()
        opts["late_registration_hours"] = 2
        _, findings, _, _ = audit_rows(
            [row(date="2026-12-20 10:30",
                 checked_date="2026-12-20 10:40")], opts)
        self.assertNotIn("late_registration",
                         codes(findings))

    def test_future_registration_warning(self):
        _, findings, _, _ = audit_rows([row(
            date="2026-12-25 10:00",
            start="2027-01-15 09:00",
            end="2027-01-15 17:00", checked="No",
            checked_date="")])
        self.assertIn("future_registration",
                      codes(findings))

    def test_checked_in_before_order_error(self):
        _, findings, _, _ = audit_rows([row(
            date="2026-12-16 10:00",
            checked_date="2026-12-15 09:00")])
        self.assertIn("checked_in_before_order",
                      codes(findings))


class MoneyTests(unittest.TestCase):
    def test_negative_price_error(self):
        _, findings, _, _ = audit_rows([row(price="-25")])
        self.assertIn("negative_price", codes(findings))

    def test_free_ticket_priced_warning(self):
        _, findings, _, _ = audit_rows(
            [row(ticket="Free Community", price="10")])
        self.assertIn("free_ticket_priced",
                      codes(findings))

    def test_paid_ticket_zero_price_warning(self):
        _, findings, _, _ = audit_rows([row(price="0")])
        self.assertIn("paid_ticket_zero_price",
                      codes(findings))

    def test_free_ticket_zero_price_clean(self):
        _, findings, _, _ = audit_rows(
            [row(ticket="Free Community", price="0")])
        self.assertEqual(findings, [])

    def test_expected_price_mismatch_error(self):
        opts = doctor.default_opts()
        opts["ticket_prices"] = {"General Admission": 25}
        _, findings, _, _ = audit_rows(
            [row(price="20")], opts)
        self.assertIn("ticket_price_mismatch",
                      codes(findings))

    def test_expected_price_match_clean(self):
        opts = doctor.default_opts()
        opts["ticket_prices"] = {"general admission": 25}
        _, findings, _, _ = audit_rows([row()], opts)
        self.assertEqual(findings, [])

    def test_price_variance_warning(self):
        _, findings, _, _ = audit_rows([
            row(),
            row(order="2", attendee="2",
                email="omar@beta.example", first="Omar",
                last="Ali", price="20")])
        self.assertIn("ticket_price_variance",
                      codes(findings))

    def test_missing_ticket_type_warning(self):
        _, findings, _, _ = audit_rows([row(ticket="")])
        self.assertIn("missing_ticket_type",
                      codes(findings))

    def test_order_total_mismatch(self):
        text = ("Order #,Attendee #,Attendee Email,"
                "Ticket Price,Order Total\n"
                "1,1,maya@acme.example,25,90\n")
        _, findings, _, _ = run_audit(text)
        self.assertIn("order_total_mismatch",
                      codes(findings))

    def test_order_total_with_fees_tolerated(self):
        text = ("Order #,Attendee #,Attendee Email,"
                "Ticket Price,Order Total\n"
                "1,1,maya@acme.example,25,25.40\n")
        _, findings, _, _ = run_audit(text)
        self.assertNotIn("order_total_mismatch",
                         codes(findings))


class DuplicateAndOrderTests(unittest.TestCase):
    def test_duplicate_attendee_id_error(self):
        _, findings, _, _ = audit_rows([
            row(quantity="2"),
            row(first="Omar", last="Ali",
                email="omar@beta.example", quantity="2")])
        self.assertIn("duplicate_attendee_id",
                      codes(findings))

    def test_duplicate_attendee_warning(self):
        _, findings, _, _ = audit_rows([
            row(quantity="2"),
            row(attendee="2", quantity="2")])
        self.assertIn("duplicate_attendee",
                      codes(findings))

    def test_duplicate_registration_other_order(self):
        _, findings, _, _ = audit_rows([
            row(), row(order="2", attendee="2")])
        self.assertIn("duplicate_registration",
                      codes(findings))
        self.assertIn("duplicate_attendee",
                      codes(findings))

    def test_many_tickets_one_email(self):
        rows = [row(order="1", attendee=str(i),
                    first="Person%d" % i, quantity="5")
                for i in range(1, 6)]
        _, findings, _, _ = audit_rows(rows)
        self.assertIn("many_tickets_one_email",
                      codes(findings))
        self.assertIn("email_multiple_names",
                      codes(findings))

    def test_many_tickets_limit_off(self):
        opts = doctor.default_opts()
        opts["max_tickets_per_email"] = 0
        rows = [row(order="1", attendee=str(i),
                    first="Person%d" % i, quantity="5")
                for i in range(1, 6)]
        _, findings, _, _ = audit_rows(rows, opts)
        self.assertNotIn("many_tickets_one_email",
                         codes(findings))

    def test_order_multiple_buyers_error(self):
        _, findings, _, _ = audit_rows([
            row(quantity="2"),
            row(attendee="2", first="Omar", last="Ali",
                email="omar@beta.example",
                buyer="other@beta.example", quantity="2")])
        self.assertIn("order_multiple_buyers",
                      codes(findings))

    def test_quantity_mismatch_error(self):
        _, findings, _, _ = audit_rows([row(quantity="4")])
        self.assertIn("quantity_mismatch",
                      codes(findings))

    def test_quantity_match_clean(self):
        _, findings, _, _ = audit_rows([
            row(quantity="2"),
            row(attendee="2", first="Omar", last="Ali",
                email="omar@beta.example",
                buyer="maya@acme.example", quantity="2")])
        self.assertEqual(findings, [])

    def test_quantity_varies_warning(self):
        _, findings, _, _ = audit_rows([
            row(quantity="2"),
            row(attendee="2", first="Omar", last="Ali",
                email="omar@beta.example", quantity="3")])
        self.assertIn("order_quantity_varies",
                      codes(findings))

    def test_orders_export_quantity_not_judged(self):
        text = ("Order #,Attendee Email,Quantity\n"
                "1,maya@acme.example,4\n")
        _, findings, _, _ = run_audit(text)
        self.assertNotIn("quantity_mismatch",
                         codes(findings))

    def test_order_no_attendees_error(self):
        _, findings, _, _ = audit_rows([row(
            first="", last="", email="",
            buyer="buyer@acme.example")])
        self.assertIn("order_no_attendees",
                      codes(findings))

    def test_zero_quantity_error(self):
        _, findings, _, _ = audit_rows([row(quantity="0")])
        self.assertIn("order_no_attendees",
                      codes(findings))


class RateAndCapacityTests(unittest.TestCase):
    def free_rows(self, total, checked):
        rows = []
        for i in range(total):
            rows.append(row(
                order=str(100 + i), attendee=str(100 + i),
                first="Free%d" % i,
                email="free%d@acme.example" % i,
                ticket="Free Community", price="0",
                checked="Yes" if i < checked else "No",
                checked_date="2026-12-20 09:05"
                if i < checked else ""))
        return rows

    def test_high_no_show_warning(self):
        _, findings, _, _ = audit_rows(
            self.free_rows(6, 2))
        self.assertIn("high_no_show", codes(findings))

    def test_no_show_not_judged_before_event(self):
        rows = [row(order=str(i), attendee=str(i),
                    first="P%d" % i,
                    email="p%d@acme.example" % i,
                    start="2027-01-15 09:00",
                    end="2027-01-15 17:00", checked="No",
                    checked_date="")
                for i in range(6)]
        _, findings, _, _ = audit_rows(rows)
        self.assertNotIn("high_no_show", codes(findings))

    def test_small_group_not_judged(self):
        _, findings, _, _ = audit_rows(
            self.free_rows(3, 0))
        self.assertNotIn("high_no_show", codes(findings))

    def test_free_no_show_gap(self):
        paid = [row(order=str(200 + i),
                    attendee=str(200 + i),
                    first="Paid%d" % i,
                    email="paid%d@acme.example" % i)
                for i in range(6)]
        _, findings, _, _ = audit_rows(
            self.free_rows(6, 1) + paid)
        self.assertIn("free_no_show_gap", codes(findings))

    def test_over_capacity_error(self):
        opts = doctor.default_opts()
        opts["capacity"] = 1
        _, findings, _, _ = audit_rows([
            row(),
            row(order="2", attendee="2", first="Omar",
                last="Ali", email="omar@beta.example")],
            opts)
        self.assertIn("over_capacity", codes(findings))

    def test_near_capacity_warning(self):
        opts = doctor.default_opts()
        opts["capacity"] = 20
        rows = [row(order=str(i), attendee=str(i),
                    first="P%d" % i,
                    email="p%d@acme.example" % i)
                for i in range(19)]
        _, findings, _, _ = audit_rows(rows, opts)
        self.assertIn("near_capacity", codes(findings))
        self.assertNotIn("over_capacity", codes(findings))

    def test_capacity_from_column(self):
        text = ("Order #,Attendee Email,Capacity\n"
                "1,maya@acme.example,1\n"
                "2,omar@beta.example,1\n")
        _, findings, _, _ = run_audit(text)
        self.assertIn("over_capacity", codes(findings))

    def test_dead_registrations_do_not_fill_capacity(self):
        opts = doctor.default_opts()
        opts["capacity"] = 1
        _, findings, _, _ = audit_rows([
            row(),
            row(order="2", attendee="2", first="Omar",
                last="Ali", email="omar@beta.example",
                status="Refunded", checked="No",
                checked_date="")], opts)
        self.assertNotIn("over_capacity", codes(findings))


class SummaryAndCliTests(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = doctor.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_health_score_formula(self):
        attendees, findings, present, rows = audit_rows(
            [row(email="bad", buyer="maya@acme.example"), row(
                order="2", attendee="2", first="Omar",
                last="Ali", email="omar@gmial.com")])
        summary = doctor.summarize(attendees, findings,
                                   present, AS_OF, rows)
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["warnings"], 1)
        self.assertEqual(summary["health"], 40)

    def test_summary_counts(self):
        attendees, findings, present, rows = audit_rows([
            row(),
            row(order="2", attendee="2", first="Omar",
                last="Ali", email="omar@beta.example",
                ticket="Free Community", price="0",
                checked="No", checked_date="")])
        summary = doctor.summarize(attendees, findings,
                                   present, AS_OF, rows)
        self.assertEqual(summary["live_registrations"], 2)
        self.assertEqual(summary["orders"], 2)
        self.assertEqual(summary["checked_in"], 1)
        self.assertEqual(summary["free_registrations"], 1)
        self.assertEqual(summary["paid_registrations"], 1)
        self.assertEqual(summary["ticket_revenue"], 25)
        self.assertEqual(
            summary["by_ticket_type"]
            ["Free Community"]["no_show_rate"], 1.0)

    def test_cli_clean_exit_zero(self):
        path = self.write(HEADER + "\n" + row() + "\n")
        code, out, _ = self.cli([path, "--as-of",
                                 "2026-12-22"])
        self.assertEqual(code, 0)
        self.assertIn("Health score: 100/100", out)
        self.assertIn("No findings", out)

    def test_cli_errors_exit_one(self):
        path = self.write(HEADER + "\n"
                          + row(email="bad") + "\n")
        code, out, _ = self.cli([path, "--as-of",
                                 "2026-12-22"])
        self.assertEqual(code, 1)
        self.assertIn("invalid_email", out)

    def test_cli_warnings_exit_zero_strict_one(self):
        path = self.write(
            HEADER + "\n"
            + row(email="maya@gmial.com") + "\n")
        code, _, _ = self.cli([path, "--as-of",
                               "2026-12-22"])
        self.assertEqual(code, 0)
        code, _, _ = self.cli([path, "--as-of",
                               "2026-12-22", "--strict"])
        self.assertEqual(code, 1)
        code, _, _ = self.cli([path, "--as-of",
                               "2026-12-22",
                               "--fail-on", "warning"])
        self.assertEqual(code, 1)
        code, _, _ = self.cli([path, "--as-of",
                               "2026-12-22", "--check"])
        self.assertEqual(code, 0)

    def test_cli_fail_on_never(self):
        path = self.write(HEADER + "\n"
                          + row(email="bad") + "\n")
        code, _, _ = self.cli([path, "--fail-on", "never"])
        self.assertEqual(code, 0)

    def test_cli_bad_file_exit_two(self):
        code, _, err = self.cli(["/no/such/file.csv"])
        self.assertEqual(code, 2)
        self.assertIn("eventbrite-attendee-doctor", err)

    def test_cli_json(self):
        path = self.write(HEADER + "\n" + row() + "\n")
        code, out, _ = self.cli([path, "--json",
                                 "--as-of", "2026-12-22"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["summary"]["health"],
                         100)
        self.assertEqual(payload["findings"], [])
        self.assertEqual(payload["tool"],
                         "eventbrite-attendee-doctor")

    def test_cli_csv_format(self):
        path = self.write(HEADER + "\n"
                          + row(email="bad") + "\n")
        code, out, _ = self.cli([path, "--format", "csv",
                                 "--as-of", "2026-12-22"])
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith(
            "severity,code,row,message"))
        self.assertIn("invalid_email", out)

    def test_cli_out_file(self):
        path = self.write(HEADER + "\n" + row() + "\n")
        out_path = path + ".report"
        self.addCleanup(
            lambda: os.path.exists(out_path)
            and os.unlink(out_path))
        code, out, _ = self.cli([path, "--out", out_path,
                                 "--as-of", "2026-12-22"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        with open(out_path) as handle:
            self.assertIn("Health score", handle.read())

    def test_cli_ticket_price_flag(self):
        path = self.write(HEADER + "\n"
                          + row(price="20") + "\n")
        code, out, _ = self.cli(
            [path, "--as-of", "2026-12-22",
             "--ticket-price", "General Admission=25"])
        self.assertEqual(code, 1)
        self.assertIn("ticket_price_mismatch", out)

    def test_cli_capacity_flag(self):
        path = self.write(HEADER + "\n" + row() + "\n"
                          + row(order="2", attendee="2",
                                first="Omar", last="Ali",
                                email="omar@beta.example")
                          + "\n")
        code, out, _ = self.cli([path, "--capacity", "1",
                                 "--as-of", "2026-12-22"])
        self.assertEqual(code, 1)
        self.assertIn("over_capacity", out)

    def test_parse_ticket_price(self):
        self.assertEqual(
            doctor.parse_ticket_price("VIP = $75"),
            ("VIP", 75.0))
        with self.assertRaises(Exception):
            doctor.parse_ticket_price("VIP")

    def test_version(self):
        self.assertEqual(doctor.VERSION, "1.0.0")

    def test_bundled_examples(self):
        base = os.path.join(os.path.dirname(__file__),
                            "..", "examples")
        expectations = {
            "clean.csv": (0, 0, 0, 100),
            "warnings-only.csv": (0, 0, 11, 82),
            "sample.csv": (1, 16, 19, 40),
        }
        for name, (exit_code, errors, warnings,
                   health) in expectations.items():
            code, out, _ = self.cli(
                [os.path.join(base, name), "--json",
                 "--as-of", "2026-12-22"])
            summary = json.loads(out)["summary"]
            self.assertEqual(code, exit_code, name)
            self.assertEqual(summary["errors"], errors,
                             name)
            self.assertEqual(summary["warnings"],
                             warnings, name)
            self.assertEqual(summary["health"], health,
                             name)


class DiffModeTests(unittest.TestCase):
    def write(self, rows):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".csv", delete=False)
        handle.write("\n".join([HEADER] + rows) + "\n")
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def run_diff(self, old_rows, new_rows, *args):
        old = self.write(old_rows)
        new = self.write(new_rows)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = doctor.main(
                [new, "--diff", old, "--as-of",
                 "2026-12-22"] + list(args))
        return code, out.getvalue(), err.getvalue()

    OLD = [
        row(order="1", attendee="101"),
        row(order="2", attendee="102", email="b@acme.example",
            status="Attending"),
        row(order="3", attendee="103", email="c@acme.example",
            ticket="General Admission"),
        row(order="4", attendee="104", email="d@acme.example",
            checked="No", checked_date=""),
        row(order="5", attendee="105", email="e@acme.example"),
    ]
    NEW = [
        row(order="1", attendee="101"),
        row(order="2", attendee="102", email="b@acme.example",
            status="Refunded", checked="No", checked_date=""),
        row(order="3", attendee="103", email="c@acme.example",
            ticket="VIP"),
        row(order="4", attendee="104", email="d@acme.example",
            checked="Yes"),
        row(order="6", attendee="106", email="f@acme.example"),
    ]

    def diff_json(self, old_rows, new_rows):
        _code, out, _err = self.run_diff(old_rows, new_rows,
                                         "--format", "json")
        return json.loads(out)["diff"]

    def test_added_removed_changed_unchanged(self):
        diff = self.diff_json(self.OLD, self.NEW)
        self.assertEqual([a["attendee_id"]
                          for a in diff["added"]], ["106"])
        self.assertEqual([a["attendee_id"]
                          for a in diff["removed"]], ["105"])
        self.assertEqual(diff["unchanged"], 1)
        changed = {a["attendee_id"]: a["changes"]
                   for a in diff["changed"]}
        self.assertEqual(sorted(changed),
                         ["102", "103", "104"])
        self.assertEqual(changed["102"]["status"],
                         {"old": "Attending",
                          "new": "Refunded"})
        self.assertEqual(changed["103"]["ticket_type"], {
            "old": "General Admission", "new": "VIP"})
        self.assertEqual(changed["104"]["checked_in"],
                         {"old": False, "new": True})

    def test_identical_exports_have_no_differences(self):
        diff = self.diff_json(self.OLD, self.OLD)
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(diff["unchanged"], len(self.OLD))

    def test_falls_back_to_order_plus_email(self):
        old = [row(order="7", attendee="",
                   email="g@acme.example", checked="No",
                   checked_date="")]
        new = [row(order="7", attendee="",
                   email="g@acme.example", checked="Yes")]
        diff = self.diff_json(old, new)
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertEqual(len(diff["changed"]), 1)
        self.assertIn("checked_in",
                      diff["changed"][0]["changes"])

    def test_text_report_appends_diff_section(self):
        _code, out, _err = self.run_diff(self.OLD, self.NEW)
        self.assertIn("Diff against the old export:", out)
        self.assertIn("Added: 1  Removed: 1  Changed: 3  "
                      "Unchanged: 1", out)
        self.assertIn("status Attending -> Refunded", out)
        self.assertIn("checked_in no -> yes", out)

    def test_sample_against_clean_example(self):
        examples = os.path.join(os.path.dirname(__file__),
                                "..", "examples")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(
                io.StringIO()):
            doctor.main([os.path.join(examples, "clean.csv"),
                         "--diff",
                         os.path.join(examples, "sample.csv"),
                         "--format", "json"])
        diff = json.loads(out.getvalue())["diff"]
        self.assertTrue(diff["removed"])

    def test_missing_old_file_exits_two(self):
        new = self.write([row()])
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(
                err):
            code = doctor.main([new, "--diff",
                                "/nonexistent/old.csv"])
        self.assertEqual(code, 2)
        self.assertIn("--diff", err.getvalue())

    def test_without_diff_output_has_no_diff_block(self):
        path = self.write(self.NEW)
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(
                io.StringIO()):
            doctor.main([path, "--format", "json"])
        self.assertNotIn("diff", json.loads(out.getvalue()))
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(
                io.StringIO()):
            doctor.main([path])
        self.assertNotIn("Diff against", out.getvalue())


if __name__ == "__main__":
    unittest.main()
