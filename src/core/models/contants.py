from django.utils.translation import gettext_lazy
class CONSTANTS:
    class ROLE:
        admin = 'admin'
        seller = 'seller'

        CHOICES = (
            (admin, gettext_lazy('Admin')),
            (seller, gettext_lazy('Seller')),
        )

    class PAYMENT_TYPE:
        debt = 'debt'
        payment = 'payment'

        CHOICES = (
            (debt, gettext_lazy('Qarz')),
            (payment, gettext_lazy('To\'lov')),
        )

    class PAYMENT_SOURCE:
        manual = 'manual'
        sale = 'sale'
        return_ = 'return'

        CHOICES = (
            (manual, gettext_lazy("Qo'lda kiritilgan")),
            (sale, gettext_lazy("Sotuvdan avtomatik")),
            (return_, gettext_lazy("Qaytarishdan avtomatik")),
        )

    class ORGANIZATION_PAYMENT_SOURCE:
        manual = 'manual'
        purchase = 'purchase'
        return_ = 'return'

        CHOICES = (
            (manual, gettext_lazy("Qo'lda kiritilgan")),
            (purchase, gettext_lazy("Xariddan avtomatik")),
            (return_, gettext_lazy("Xarid qaytarishdan avtomatik")),
        )

    class DOC_PURCHASE_STATUS:
        pending = 'pending'
        completed = 'completed'

        CHOICES = (
            (pending, gettext_lazy("Kutilmoqda")),
            (completed, gettext_lazy("Sotib olindi")),
        )

    class DOC_PURCHASE_RETURN_REASON:
        defective = 'defective'

        CHOICES = (
            (defective, gettext_lazy('Nuqsonli')),
        )

    class DOC_ORDER_PAYMENT_STATUS:
        paid = 'paid'
        partial_paid = 'partial_paid'
        debt = 'debt'
        overdue = 'overdue'

        CHOICES = (
            (paid, gettext_lazy("To'langan")),
            (partial_paid, gettext_lazy("Qisman to'langan")),
            (debt, gettext_lazy("Qarzga olingan")),
            (overdue, gettext_lazy("Muddati o'tgan")),
        )

    class DOC_ORDER_PAYMENT_METHOD:
        cash = 'cash'
        card = 'card'

        CHOICES = (
            (cash, gettext_lazy("Naqd pul")),
            (card, gettext_lazy('Plastik karta')),
        )

    class DOC_ORDER_STATUS:
        pending = 'pending'
        completed = 'completed'

        CHOICES = (
            (pending, gettext_lazy("Kutilmoqda")),
            (completed, gettext_lazy("Sotilgan")),
        )

    class DOC_ORDER_RETURN_STATUS:
        pending = 'pending'
        completed = 'completed'

        CHOICES = (
            (pending, gettext_lazy("Kutilmoqda")),
            (completed, gettext_lazy("Qaytarildi")),
        )
