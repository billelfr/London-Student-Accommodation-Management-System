from django.db import migrations


DELETE_DUPLICATE_FAVOURITES = """
    DELETE FROM operations_favourite AS duplicate
    USING operations_favourite AS original
    WHERE duplicate.ctid < original.ctid
      AND duplicate.user_id = original.user_id
      AND duplicate.feature_key = original.feature_key
"""

ADD_FAVOURITE_PRIMARY_KEY = """
    ALTER TABLE operations_favourite
    ADD CONSTRAINT operations_favourite_pkey
    PRIMARY KEY (user_id, feature_key)
"""

DROP_FAVOURITE_PRIMARY_KEY = """
    ALTER TABLE operations_favourite
    DROP CONSTRAINT operations_favourite_pkey
"""


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0004_complaint_complaint_status_valid_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            sql=DELETE_DUPLICATE_FAVOURITES,
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            sql=ADD_FAVOURITE_PRIMARY_KEY,
            reverse_sql=DROP_FAVOURITE_PRIMARY_KEY,
        ),
    ]
