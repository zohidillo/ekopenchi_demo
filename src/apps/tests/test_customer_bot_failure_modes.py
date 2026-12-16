"""The failure modes of the customer bot (docs/OZGARISHLAR.md "Haridorlar uchun Telegram bot") and the test that covers
each one. This index fails when a covering test is renamed or removed."""
import importlib

from django.test import SimpleTestCase

FAILURE_MODES = {
    1: ("Unlinked customer presses /start: onboarding + contact button, no data, request stored",
        "test_customer_bot.OnboardingTests.test_guest_start_stores_request_and_asks_for_phone_no_data"),
    2: ("Unlinked customer sends random text / presses an old button: status text / stale, no data",
        "test_customer_bot.OnboardingTests.test_guest_random_text_and_old_button_show_no_data"),
    3: ("Contact of another person is shared: refused, nothing stored",
        "test_customer_bot.OnboardingTests.test_contact_of_another_person_is_refused_and_nothing_stored"),
    4: ("Linked customer opens someone else's waybill via a crafted callback: stale, nothing sent",
        "test_customer_bot.CustomerMenuTests.test_crafted_callback_for_someone_elses_waybill_sends_nothing"),
    5: ("Customer blocked the bot, sale completed: failed, is_blocked, web shows it, no error for staff",
        "test_customer_notify.QueueTests.test_blocked_customer_marks_failed_and_sets_blocked"),
    6: ("Blocked customer writes /start again: is_blocked cleared, menu shown",
        "test_customer_bot.CustomerMenuTests.test_blocked_customer_writes_again_and_is_unblocked"),
    7: ("No internet when the sale completes: pending, sent automatically later",
        "test_customer_notify.QueueTests.test_offline_keeps_pending_and_sends_later"),
    8: ("Laptop off for 3 days: pending under 7 days sent, older ones expire",
        "test_customer_notify.QueueTests.test_old_pending_notifications_expire"),
    9: ("Customer deleted: link and notifications removed by cascade, bot answers as guest",
        "test_customer_bot.OnboardingTests.test_deleted_customer_becomes_a_guest"),
    10: ("Same chat linked twice / staff chat linked: form error, nothing changed",
         "test_customer_linking.LinkingPageTests.test_same_chat_linked_twice_is_refused"),
    11: ("Two staff press \"Ulash\" at the same time: row lock, one wins, the other sees an error",
         "test_customer_linking.ConcurrentLinkTests.test_two_staff_press_link_at_the_same_time"),
    12: ("Customer with 0 orders / 0 payments / 0 debt: friendly empty states",
         "test_customer_bot.CustomerMenuTests.test_empty_states"),
    13: ("Very long note in manual debt: truncated to fit 4096",
         "test_customer_bot.CustomerMenuTests.test_long_manual_debt_notes_fit_into_one_message"),
    14: ("23:00 report: only staff recipients get it, linked customers never",
         "test_customer_notify.RunnerQueueTests.test_daily_report_goes_only_to_staff"),
    15: ("Customer presses the same waybill 3 times fast: one PDF",
         "test_customer_bot.CustomerWaybillRunnerTests.test_same_waybill_pressed_three_times_fast_sends_one_pdf"),
}
# also covering 10: test_customer_linking.LinkingPageTests.test_link_rejects_staff_chat
# also covering 5 (the web side): test_customer_linking.CustomerPageTests.test_customer_page_states,
#                                 test_customer_send_button.SendButtonTests.test_send_button_blocked_409


class FailureModeIndexTests(SimpleTestCase):
    def test_every_failure_mode_has_a_test(self):
        self.assertEqual(sorted(FAILURE_MODES), list(range(1, 16)))
        for number, (_, path) in FAILURE_MODES.items():
            module_name, class_name, test_name = path.split(".")
            module = importlib.import_module(f"src.apps.tests.{module_name}")
            with self.subTest(mode=number):
                self.assertTrue(callable(getattr(getattr(module, class_name), test_name, None)), path)
