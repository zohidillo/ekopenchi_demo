from drf_yasg.inspectors import SwaggerAutoSchema


class MobileProductsAutoSchema(SwaggerAutoSchema):
    def get_tags(self, operation_keys=None):
        return ["Mobile Products"]


class MobileCustomersAutoSchema(SwaggerAutoSchema):
    def get_tags(self, operation_keys=None):
        return ["Mobile Customers"]


class MobileDebtsAutoSchema(SwaggerAutoSchema):
    def get_tags(self, operation_keys=None):
        return ["Mobile Debts"]


class MobileOrdersAutoSchema(SwaggerAutoSchema):
    def get_tags(self, operation_keys=None):
        return ["Mobile Orders"]
