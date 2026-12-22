# P4-21b: EventEntry.pool_band is renamed loan_band (decided by Jim 2026-12-22).

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ("events", "0013_entry_added_by_device"),
        ("registry", "0018_loan_band_rename"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="evententry", name="entry_pool_band_uncollected_once"),
        migrations.RenameField(model_name="evententry", old_name="pool_band", new_name="loan_band"),
        migrations.AddConstraint(
            model_name="evententry",
            constraint=models.UniqueConstraint(
                condition=Q(
                    loan_band__isnull=False,
                    band_collected_at__isnull=True,
                    band_lost_at__isnull=True,
                ),
                fields=("loan_band",),
                name="entry_loan_band_uncollected_once",
            ),
        ),
    ]
