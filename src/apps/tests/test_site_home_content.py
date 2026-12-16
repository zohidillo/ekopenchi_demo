"""The home page's content fields of SiteSettings: the FAQ lines, their clean() errors, the hero title's last word,
the trust numbers' limits, the hero picture's fallback order and the "Bosh sahifa" card of the CRM settings form."""
from django.core.exceptions import ValidationError
from django.test import TestCase

import src.core.models as core_models
from src.apps.core.forms.site import SiteSettingsForm
from src.apps.public.views import hero_photo, published_works, with_covers
from src.apps.tests.test_public_pages import make_work
from src.apps.tests.test_public_site_routing import PublicMediaTestMixin

FAQ = ("O'lchov pullikmi? | Yo'q, Andijon shahri bo'ylab bepul.\n"
       "Bu qatorda belgi yo'q\n"
       "Necha kunda tayyor bo'ladi? |  Odatda 3–7 ish kuni. \n")


def settings_row(**fields):
    site = core_models.SiteSettings.get_solo()
    site.phone_1 = "+998900000000"
    for name, value in fields.items():
        setattr(site, name, value)
    return site


class FaqTests(TestCase):
    def test_faq_items_parsing(self):
        site = settings_row(faq_text=FAQ)
        self.assertEqual(site.faq_items(), [("O'lchov pullikmi?", "Yo'q, Andijon shahri bo'ylab bepul."),
                                            ("Necha kunda tayyor bo'ladi?", "Odatda 3–7 ish kuni.")])
        self.assertEqual(settings_row(faq_text="").faq_items(), [])
        self.assertEqual(settings_row(faq_text="Savol? | Javob | qo'shimcha").faq_items(),
                         [("Savol?", "Javob | qo'shimcha")])

    def test_clean_names_the_bad_line(self):
        site = settings_row(faq_text="Yaxshi? | Ha.\n | Javobi bor, savoli yo'q\nSavol bor? |\nOddiy matn")
        with self.assertRaises(ValidationError) as caught:
            site.full_clean()
        self.assertEqual(caught.exception.message_dict["faq_text"], [
            "2-qatorda savol yoki javob bo'sh. \"Savol? | Javob.\" ko'rinishida yozing.",
            "3-qatorda savol yoki javob bo'sh. \"Savol? | Javob.\" ko'rinishida yozing."])
        self.assertEqual(site.faq_items(), [("Yaxshi?", "Ha.")])  # the page skips the broken lines


class HeroAndStatsTests(TestCase):
    def test_hero_title_last_word(self):
        self.assertEqual(settings_row().hero_title_parts, ("Issiq va jim uy —", "Andijonda"))
        self.assertEqual(settings_row(hero_title="  Deraza  va eshik ").hero_title_parts, ("Deraza va", "eshik"))
        self.assertEqual(settings_row(hero_title="Ekopenchi").hero_title_parts, ("", "Ekopenchi"))

    def test_number_limits_in_uzbek(self):
        site = settings_row(years_experience=61, warranty_years=0, projects_count=2_000_000)
        with self.assertRaises(ValidationError) as caught:
            site.full_clean()
        errors = caught.exception.message_dict
        self.assertEqual(errors["years_experience"], ["Tajriba 60 yildan oshmasin."])
        self.assertEqual(errors["warranty_years"], ["Kafolat kamida 1 yil bo'lsin."])
        self.assertEqual(errors["projects_count"], ["Ob'ektlar soni juda katta: 1 000 000 dan oshmasin."])

    def test_stats_shown_only_with_a_number(self):
        self.assertFalse(settings_row().stats_shown)  # free_measure alone is a chip, not the block
        self.assertTrue(settings_row(warranty_years=5).stats_shown)
        self.assertTrue(settings_row(projects_count=800).stats_shown)


class HeroPhotoTests(PublicMediaTestMixin, TestCase):
    def newest(self):
        return list(with_covers(published_works()).order_by("-published_at", "-id")[:6])

    def test_fallback_order(self):
        site = settings_row()
        self.assertIsNone(hero_photo(site, []))  # no work at all: the template draws a window
        old = make_work(title="Eski ish", days_ago=30)
        new = make_work(title="Yangi ish")
        self.assertEqual(hero_photo(site, self.newest()).work_id, new.pk)  # the newest work's cover
        site.hero_work = old
        self.assertEqual(hero_photo(site, self.newest()).work_id, old.pk)  # the chosen work
        for index in range(6):
            make_work(title=f"Ish {index}", days_ago=index)
        newest = self.newest()
        with self.assertNumQueries(2):  # the chosen work is no longer among the newest six: work + cover
            self.assertEqual(hero_photo(site, newest).work_id, old.pk)
        site.hero_work = newest[2]
        with self.assertNumQueries(0):  # among them: nothing to load
            self.assertEqual(hero_photo(site, newest).work_id, newest[2].pk)
        site.hero_work = old
        core_models.SiteWork.objects.filter(pk=old.pk).update(is_published=False)
        self.assertEqual(hero_photo(site, self.newest()).work_id, self.newest()[0].pk)  # hidden: back to the newest


class SettingsFormTests(PublicMediaTestMixin, TestCase):
    def test_bosh_sahifa_card_and_published_works_only(self):
        shown = make_work(title="Ko'rinadi")
        hidden = make_work(title="Yashirin", published=False)
        form = SiteSettingsForm(instance=settings_row())
        titles = [title for title, _fields in form.groups()]
        self.assertIn("Bosh sahifa", titles)
        names = [field.name for title, fields in form.groups() if title == "Bosh sahifa" for field in fields]
        self.assertEqual(names, ["hero_title", "hero_work", "years_experience", "projects_count", "warranty_years",
                                 "free_measure", "faq_text"])
        choices = list(form.fields["hero_work"].queryset)
        self.assertEqual(choices, [shown])
        data = {"company_name": "Ekopenchi", "phone_1": "+998900000000", "hero_work": hidden.pk,
                "years_experience": "0", "faq_text": "Savol? |", "is_site_enabled": "on"}
        form = SiteSettingsForm(data, instance=settings_row())
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["hero_work"],
                         ["Bu ish topilmadi yoki saytda yashirin: ro'yxatdan qaytadan tanlang."])
        self.assertEqual(form.errors["years_experience"], ["Tajriba kamida 1 yil bo'lsin."])
        self.assertEqual(form.errors["faq_text"],
                         ["1-qatorda savol yoki javob bo'sh. \"Savol? | Javob.\" ko'rinishida yozing."])
