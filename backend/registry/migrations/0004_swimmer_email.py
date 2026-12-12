from django.db import migrations, models


class Migration(migrations.Migration):
    """Required swimmer email (REQ-REG-01). Only development data exists, so existing
    rows get an obviously invalid placeholder to be corrected by an organizer."""

    dependencies = [
        ("registry", "0003_swimgroup_duplicate_window_seconds"),
    ]

    operations = [
        migrations.AddField(
            model_name="swimmer",
            name="email",
            field=models.EmailField(default="unknown@example.invalid", max_length=254),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="swimmer",
            constraint=models.CheckConstraint(
                condition=models.Q(("email", ""), _negated=True),
                name="swimmer_email_required",
            ),
        ),
    ]
