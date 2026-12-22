# P4-21b: "pool band" is renamed "loan band" (decided by Jim 2026-12-22).
# Wristband rows change kind "pool" -> "loan". BandChange is append-only (database
# trigger), so its past old/new values stay "pool"; the band page shows them as "Loan".

from django.db import migrations, models
from django.db.models import Q


def pool_to_loan(apps, schema_editor):
    apps.get_model("registry", "Wristband").objects.filter(kind="pool").update(kind="loan")


def loan_to_pool(apps, schema_editor):
    apps.get_model("registry", "Wristband").objects.filter(kind="loan").update(kind="pool")


class Migration(migrations.Migration):

    dependencies = [
        ("registry", "0017_swimmer_merged_into"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="wristband", name="wristband_pool_has_no_swimmer"),
        migrations.RemoveConstraint(model_name="wristband", name="wristband_handed_out_is_pool"),
        migrations.AlterField(
            model_name="wristband",
            name="kind",
            field=models.CharField(
                choices=[("personal", "Personal"), ("loan", "Loan")], default="loan", max_length=10
            ),
        ),
        migrations.AlterField(
            model_name="wristband",
            name="status",
            field=models.CharField(
                choices=[
                    ("available", "Available"),
                    ("allocated", "Allocated (personal)"),
                    ("handed_out", "Handed out (loan)"),
                    ("lost", "Lost"),
                    ("retired", "Retired"),
                ],
                default="available",
                max_length=12,
            ),
        ),
        migrations.RunPython(pool_to_loan, loan_to_pool),
        migrations.AddConstraint(
            model_name="wristband",
            constraint=models.CheckConstraint(
                condition=Q(kind="personal") | Q(allocated_swimmer__isnull=True),
                name="wristband_loan_has_no_swimmer",
            ),
        ),
        migrations.AddConstraint(
            model_name="wristband",
            constraint=models.CheckConstraint(
                condition=~Q(status="handed_out") | Q(kind="loan"),
                name="wristband_handed_out_is_loan",
            ),
        ),
    ]
