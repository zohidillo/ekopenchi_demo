"""Bot: posting works to the public site (handlers, src/services/site_works.py, runner, api.download_file)."""
import logging
from unittest import mock

import requests
from django.test import TestCase, override_settings

import src.core.models as core_models
from src.apps.tests.test_public_site_routing import PublicMediaTestMixin
from src.apps.tests.test_site_images import jpeg_with_gps
from src.apps.tests.test_telegram_bot import TOKEN, buttons, callback
from src.services.telegram_bot import handlers as h
from src.services.telegram_bot import keyboards
from src.services.telegram_bot import runner as bot_runner
from src.services.telegram_bot.api import Result, TelegramAPI

USTA = 6001
SELLER_CHAT = 6002
GUEST = 6003
CUSTOMER_CHAT = 6004
BASE = "https://ekopenchi.uz"


def photo_message(unique_id, caption=None, chat_id=USTA, media_group_id=None, update_id=1, message_id=50):
    message = {"message_id": message_id, "date": 1, "chat": {"id": chat_id, "type": "private"},
               "from": {"id": chat_id},
               "photo": [{"file_id": f"small-{unique_id}", "file_unique_id": f"s{unique_id}", "width": 90, "height": 60},
                         {"file_id": f"big-{unique_id}", "file_unique_id": unique_id, "width": 1280, "height": 960}]}
    if caption is not None:
        message["caption"] = caption
    if media_group_id:
        message["media_group_id"] = media_group_id
    return {"update_id": update_id, "message": message}


class FakeSiteAPI:
    """Stands in for TelegramAPI: getUpdates batches in turn, getFile/download per file id, message ids counting up."""

    def __init__(self, batches=(), files=None, download_error=None, edit_kind=None):
        self.token = TOKEN
        self.batches = list(batches)
        self.files = files or {}
        self.download_error = download_error
        self.edit_kind = edit_kind
        self.calls = []
        self.next_message_id = 900

    def refresh_token(self):
        return self.token

    def get_updates(self, offset, timeout=25):
        self.calls.append(("get_updates", offset))
        return Result(True, "ok", data=self.batches.pop(0) if self.batches else [])

    def get_file(self, file_id):
        self.calls.append(("get_file", file_id))
        return Result(True, "ok", data={"file_path": f"photos/{file_id}.jpg", "file_size": 1000})

    def download_file(self, file_path, max_bytes=None):
        self.calls.append(("download_file", file_path))
        if self.download_error:
            return Result(False, self.download_error, "x")
        file_id = file_path.split("/")[-1][:-4]
        return Result(True, "ok", data=self.files.get(file_id, jpeg_with_gps(320, 240)))

    def send_message(self, chat_id, text, reply_markup=None):
        self.next_message_id += 1
        self.calls.append(("send_message", chat_id, text, reply_markup))
        return Result(True, "ok", data={"message_id": self.next_message_id})

    def edit_message_text(self, chat_id, message_id, text, reply_markup=None):
        self.calls.append(("edit_message_text", chat_id, message_id, text, reply_markup))
        if self.edit_kind:
            return Result(False, self.edit_kind, "x")
        return Result(True, "ok")

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append((name,) + args)
            return Result(True, "ok")

        return call

    def named(self, name):
        return [call for call in self.calls if call[0] == name]


@override_settings(PUBLIC_SITE_URL=BASE)
class SiteBotTests(PublicMediaTestMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.usta = core_models.TelegramRecipient.objects.create(name="Usta", chat_id=USTA, can_post_to_site=True)
        self.seller = core_models.TelegramRecipient.objects.create(name="Sotuvchi", chat_id=SELLER_CHAT)
        self.t = 1000.0
        for name in ("close_old_connections", "connection"):
            patcher = mock.patch.object(bot_runner, name)
            patcher.start()
            self.addCleanup(patcher.stop)

    def runner(self, api):
        def sleep(seconds):
            self.t += seconds

        return bot_runner.BotRunner(api=api, sleep=sleep, clock=lambda: self.t)

    def run_batches(self, *batches, **api_options):
        api = FakeSiteAPI(batches, **api_options)
        runner = self.runner(api)
        with self.captureOnCommitCallbacks(execute=True):
            for _ in batches:
                self.assertEqual(runner.run_once(), 0)  # polling goes on whatever happened to a photo
        return api

    # ---- handlers ----
    def test_handler_returns_save_action_for_the_largest_photo_and_image_documents(self):
        (action,) = h.handle_update(photo_message("u1", caption="Oq deraza", media_group_id="g7"))
        self.assertEqual(action, h.SaveSitePhoto(USTA, 50, "big-u1", "u1", "Oq deraza", "g7"))
        document = {"update_id": 2, "message": {"message_id": 51, "date": 1, "chat": {"id": USTA, "type": "private"},
                                                "document": {"file_id": "doc1", "file_unique_id": "d1",
                                                             "mime_type": "image/png"}}}
        self.assertEqual(h.handle_update(document), [h.SaveSitePhoto(USTA, 51, "doc1", "d1", "", None)])
        document["message"]["document"]["mime_type"] = "application/pdf"
        self.assertEqual(h.handle_update(document), [])  # other documents: ignored as before

    def test_menu_and_ishlar_only_for_recipients_with_the_flag(self):
        (start,) = h.handle_update({"update_id": 1, "message": {"message_id": 1, "date": 1, "text": "/start",
                                                                "chat": {"id": USTA, "type": "private"}}})
        self.assertEqual(start.reply_markup["keyboard"][-1], [{"text": keyboards.BUTTON_SITE_WORKS}])
        (seller_start,) = h.handle_update({"update_id": 1, "message": {"message_id": 1, "date": 1, "text": "/start",
                                                                       "chat": {"id": SELLER_CHAT, "type": "private"}}})
        self.assertEqual(seller_start.reply_markup["keyboard"], [[{"text": "👥 Haridorlar"}, {"text": "📊 Bugungi hisobot"}]])

        (empty,) = h.handle_update({"update_id": 1, "message": {"message_id": 1, "date": 1, "text": "/ishlar",
                                                                "chat": {"id": USTA, "type": "private"}}})
        self.assertEqual(empty.text, h.SITE_NO_WORKS)
        for index in range(7):
            core_models.SiteWork.objects.create(title=f"Ish {index}", category="door", is_published=index != 6)
        with self.assertNumQueries(2):  # access check + one list query with the photo counts
            (listing,) = h.handle_update({"update_id": 1, "message": {
                "message_id": 1, "date": 1, "text": keyboards.BUTTON_SITE_WORKS, "chat": {"id": USTA, "type": "private"}}})
        self.assertIn("1. Ish 6 — Eshik · 0 ta rasm · yashirin", listing.text)
        self.assertEqual(len(buttons(listing.reply_markup)), 5)
        self.assertTrue(all(b["callback_data"].startswith("sw:open:") for b in buttons(listing.reply_markup)))
        (seller,) = h.handle_update({"update_id": 1, "message": {"message_id": 1, "date": 1, "text": "/ishlar",
                                                                 "chat": {"id": SELLER_CHAT, "type": "private"}}})
        self.assertEqual(seller.text, h.GREETING)

    def test_photo_from_staff_without_flag_customer_and_guest(self):
        api = self.run_batches([photo_message("a1", chat_id=SELLER_CHAT, media_group_id="g1", update_id=1),
                                photo_message("a2", chat_id=SELLER_CHAT, media_group_id="g1", update_id=2)])
        sent = api.named("send_message")
        self.assertEqual([call[2] for call in sent], [h.SITE_NO_PERMISSION])  # once for the whole album
        self.assertEqual(h.SITE_NO_PERMISSION,
                         "Saytga rasm joylash uchun ruxsat yo'q. Admin 'Sozlamalar → Telegram'da yoqishi kerak.")
        self.assertFalse(core_models.SiteWork.objects.exists())
        self.assertEqual(api.named("get_file"), [])

        # a guest and a linked customer get what they got before the site existed
        self.assertEqual([a.text for a in h.handle_update(photo_message("b1", chat_id=GUEST))], [h.GUEST_WELCOME])
        customer = core_models.Customer.objects.create(first_name="Ali")
        core_models.CustomerTelegram.objects.create(customer=customer, chat_id=CUSTOMER_CHAT)
        from src.services.telegram_bot import customer_menu
        self.assertEqual([a.text for a in h.handle_update(photo_message("c1", chat_id=CUSTOMER_CHAT))],
                         [customer_menu.HELP])
        self.assertFalse(core_models.SiteWork.objects.exists())

    # ---- posting ----
    def test_single_photo_with_caption_one_work_one_reply_with_buttons(self):
        api = self.run_batches([photo_message("p1", caption="Oq deraza, 3 tavaqa\nProfil 70 mm\nAndijon", update_id=5)])
        work = core_models.SiteWork.objects.get()
        self.assertEqual((work.title, work.description), ("Oq deraza, 3 tavaqa", "Profil 70 mm\nAndijon"))
        self.assertEqual((work.source, work.author_chat_id, work.is_published), ("bot", USTA, True))
        self.assertEqual(work.photos.count(), 1)
        self.assertTrue(work.photos.get().is_cover)
        (sent,) = api.named("send_message")
        self.assertEqual(sent[2], f"Saytga joylandi: Oq deraza, 3 tavaqa\nRasmlar: 1\nTuri: Boshqa\n"
                                  f"{BASE}/ishlar/{work.pk}-oq-deraza-3-tavaqa/")
        keyboard = sent[3]["inline_keyboard"]
        self.assertEqual([b["text"] for b in keyboard[0]], ["Deraza", "Eshik", "Balkon", "✅ Boshqa"])
        self.assertEqual([b["callback_data"] for b in keyboard[1]], [f"sw:hide:{work.pk}", f"sw:del:{work.pk}"])
        self.assertEqual(work.bot_reply_message_id, 901)
        self.assertEqual(api.named("edit_message_text"), [])
        self.assertEqual(core_models.TelegramBotState.load().last_update_id, 5)

    def test_album_split_across_two_batches_is_one_work_one_message_two_edits(self):
        album = [photo_message(f"al{i}", media_group_id="alb", update_id=10 + i, message_id=60 + i) for i in range(3)]
        api = self.run_batches(album[:2], album[2:])
        work = core_models.SiteWork.objects.get()
        self.assertEqual(work.photos.count(), 3)
        self.assertEqual(work.title, core_models.DEFAULT_WORK_TITLE)
        self.assertEqual(len(api.named("send_message")), 1)
        edits = api.named("edit_message_text")
        self.assertEqual(len(edits), 2)
        self.assertTrue(all(call[2] == work.bot_reply_message_id for call in edits))
        self.assertIn("Rasmlar: 3", edits[-1][3])
        self.assertEqual(list(work.photos.order_by("position").values_list("telegram_file_unique_id", flat=True)),
                         ["al0", "al1", "al2"])

    def test_caption_on_the_second_album_photo_fills_the_title(self):
        api = self.run_batches([photo_message("c0", media_group_id="cap", update_id=1),
                                photo_message("c1", caption="Balkon yopildi\n5 metr", media_group_id="cap", update_id=2)])
        work = core_models.SiteWork.objects.get()
        self.assertEqual((work.title, work.description, work.slug), ("Balkon yopildi", "5 metr", "balkon-yopildi"))
        self.assertIn("Saytga joylandi: Balkon yopildi", api.named("edit_message_text")[-1][3])

    def test_duplicate_update_creates_no_new_photo(self):
        update = photo_message("dup", caption="Eshik", update_id=7)
        api = self.run_batches([update], [dict(update, update_id=8)])
        self.assertEqual(core_models.SiteWorkPhoto.objects.count(), 1)
        self.assertEqual(core_models.SiteWork.objects.count(), 1)
        self.assertEqual(len(api.named("download_file")), 1)

    def test_download_error_and_bad_image_keep_polling_and_leave_no_empty_work(self):
        api = self.run_batches([photo_message("e1", update_id=3)], download_error="network")
        self.assertFalse(core_models.SiteWork.objects.exists())
        self.assertEqual([c[2] for c in api.named("send_message")],
                         ["Rasmni saqlab bo'lmadi: Rasmni Telegramdan yuklab bo'lmadi, qaytadan yuboring."])
        self.assertEqual(core_models.TelegramBotState.load().last_update_id, 3)

        api = self.run_batches([photo_message("e2", update_id=4)], files={"big-e2": b"this is not a picture"})
        self.assertFalse(core_models.SiteWork.objects.exists())
        self.assertEqual([c[2] for c in api.named("send_message")],
                         ["Rasmni saqlab bo'lmadi: Faqat JPG, PNG yoki WebP rasm yuboring."])

        # an album keeps its good photos when one of them is bad
        api = self.run_batches([photo_message("g1", media_group_id="mix", update_id=5),
                                photo_message("g2", media_group_id="mix", update_id=6)],
                               files={"big-g2": b"broken"})
        self.assertEqual(core_models.SiteWork.objects.get().photos.count(), 1)

        with mock.patch.object(bot_runner.site_works, "save_from_telegram", side_effect=RuntimeError("boom")):
            api = self.run_batches([photo_message("e3", update_id=9)])
        self.assertEqual([c[2] for c in api.named("send_message")], ["Rasmni saqlab bo'lmadi. Qaytadan yuboring."])
        self.assertEqual(core_models.TelegramBotState.load().last_update_id, 9)

    # ---- buttons ----
    def test_callbacks_category_hide_show_delete_with_confirmation(self):
        work = core_models.SiteWork.objects.create(title="Ish", author_chat_id=USTA)
        actions = h.handle_update(callback(f"sw:cat:{work.pk}:balcony", chat_id=USTA))
        self.assertEqual(actions[0], h.AnswerCallback("q1", "Turi: Balkon"))
        self.assertIsInstance(actions[1], h.EditMessage)
        self.assertIn("Turi: Balkon", actions[1].text)
        self.assertEqual(buttons(actions[1].reply_markup)[2]["text"], "✅ Balkon")
        work.refresh_from_db()
        self.assertEqual(work.category, "balcony")

        actions = h.handle_update(callback(f"sw:hide:{work.pk}", chat_id=USTA))
        work.refresh_from_db()
        self.assertFalse(work.is_published)
        self.assertIn("Holati: yashirin", actions[1].text)
        self.assertEqual(buttons(actions[1].reply_markup)[4]["callback_data"], f"sw:show:{work.pk}")
        h.handle_update(callback(f"sw:show:{work.pk}", chat_id=USTA))
        work.refresh_from_db()
        self.assertTrue(work.is_published)

        actions = h.handle_update(callback(f"sw:del:{work.pk}", chat_id=USTA))
        self.assertIn("o'chirilsinmi", actions[1].text)
        self.assertEqual([b["text"] for b in buttons(actions[1].reply_markup)], ["Ha, o'chirish", "Yo'q"])
        self.assertTrue(core_models.SiteWork.objects.filter(pk=work.pk).exists())
        actions = h.handle_update(callback(f"sw:no:{work.pk}", chat_id=USTA))
        self.assertIn("Saytga joylandi: Ish", actions[1].text)

        api = self.run_batches([{**callback(f"sw:delok:{work.pk}", chat_id=USTA), "update_id": 20}])
        self.assertFalse(core_models.SiteWork.objects.filter(pk=work.pk).exists())
        self.assertEqual([c[3] for c in api.named("edit_message_text")], ["Saytdan o'chirildi: Ish"])

    def test_stale_and_forged_callbacks_change_nothing(self):
        work = core_models.SiteWork.objects.create(title="Ish", author_chat_id=USTA)
        self.assertEqual(h.handle_update(callback("sw:hide:999999", chat_id=USTA)), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        for forged in ("sw:cat:1:garage", "sw:hide:-1", "sw:hide:1 ", "sw:drop:1", f"sw:hide:{work.pk}:x"):
            self.assertEqual(h.handle_update(callback(forged, chat_id=USTA)), [h.AnswerCallback("q1", h.STALE_BUTTON)])
        for chat_id, answer in ((SELLER_CHAT, h.SITE_NO_PERMISSION), (GUEST, h.STALE_BUTTON)):
            for data in (f"sw:delok:{work.pk}", f"sw:hide:{work.pk}", f"sw:cat:{work.pk}:door"):
                self.assertEqual(h.handle_update(callback(data, chat_id=chat_id)), [h.AnswerCallback("q1", answer)])
        work.refresh_from_db()
        self.assertEqual((work.is_published, work.category), (True, "other"))
        self.usta.can_post_to_site = False
        self.usta.save()
        self.assertEqual(h.handle_update(callback(f"sw:delok:{work.pk}", chat_id=USTA)),
                         [h.AnswerCallback("q1", h.SITE_NO_PERMISSION)])
        self.assertTrue(core_models.SiteWork.objects.filter(pk=work.pk).exists())
        for data in ("sw:cat:123456789012:window", "sw:delok:123456789012"):
            self.assertLessEqual(len(data.encode()), 64)


class DownloadFileTests(TestCase):
    def api(self, response=None, error=None):
        session = mock.Mock()
        if error is not None:
            session.get.side_effect = error
        else:
            session.get.return_value.__enter__ = lambda *_: response
            session.get.return_value.__exit__ = lambda *_: False
        return TelegramAPI(session=session, token_getter=lambda: TOKEN)

    def response(self, body, length=None, status=200):
        response = mock.Mock(status_code=status, content=b"{}", headers={} if length is None else {"Content-Length": str(length)})
        response.iter_content = lambda size: [body[i:i + size] for i in range(0, len(body), size)]
        response.json = lambda: {}
        return response

    def test_size_limits_and_truncation(self):
        ok = self.api(self.response(b"x" * 100, 100)).download_file("photos/a.jpg", max_bytes=1000)
        self.assertEqual((ok.ok, ok.data), (True, b"x" * 100))
        self.assertEqual(self.api(self.response(b"x" * 10, 5000)).download_file("p.jpg", max_bytes=1000).kind, "too_large")
        self.assertEqual(self.api(self.response(b"x" * 1500)).download_file("p.jpg", max_bytes=1000).kind, "too_large")
        self.assertEqual(self.api(self.response(b"x" * 50, 100)).download_file("p.jpg").kind, "network")
        self.assertEqual(self.api(self.response(b"", status=404)).download_file("p.jpg").ok, False)
        self.assertEqual(self.api(self.response(b"")).download_file("../../etc").kind, "bad_request")

    def test_token_never_reaches_the_log(self):
        url = f"https://api.telegram.org/file/bot{TOKEN}/photos/a.jpg"
        api = self.api(error=requests.ConnectionError(f"Max retries exceeded with url: {url}"))
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger("src").warning("start")
            result = api.download_file("photos/a.jpg")
            from src.services import site_works
            with mock.patch.object(api, "get_file", return_value=Result(True, "ok", data={"file_path": "photos/a.jpg"})):
                self.assertEqual(site_works.download(api, "file-id"), (None, site_works.DOWNLOAD_FAILED))
        self.assertEqual(result.kind, "network")
        self.assertNotIn(TOKEN, result.message_uz)
        output = "\n".join(logs.output)
        self.assertIn("site photo download failed (network)", output)
        self.assertNotIn(TOKEN, output)
        self.assertNotIn(TOKEN.split(":")[1], output)
