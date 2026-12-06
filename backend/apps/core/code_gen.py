import re
from django.db import transaction


def generate_sequential_code(model_class, field_name: str, prefix: str, width: int = 4) -> str:
    """
    Generate the next sequential business identifier like CUST0001, LN0001, PAY0001.
    Safe when called inside an atomic block.
    """
    with transaction.atomic():
        qs = model_class.objects.filter(**{f"{field_name}__startswith": prefix}).values_list(
            field_name, flat=True
        )
        max_num = 0
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
        for code in qs:
            match = pattern.match(str(code or ""))
            if match:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
        return f"{prefix}{max_num + 1:0{width}d}"
