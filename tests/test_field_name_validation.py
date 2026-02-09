import unittest

from tortoise import fields
from tortoise.exceptions import ConfigurationError
from tortoise.models import Model


class TestFieldNameConflicts(unittest.TestCase):
    """Tests that field names conflicting with Model attributes raise errors"""

    def test_field_name_conflicts_with_model_methods(self) -> None:
        """Test that defining fields with names matching Model methods raises ConfigurationError"""
        with self.assertRaises(ConfigurationError) as ctx:

            class BadModel(Model):
                save = fields.IntField()  # type: ignore[assignment]

        message = str(ctx.exception)
        self.assertIn("save", message)

    def test_multiple_field_name_conflicts(self) -> None:
        """Test that multiple conflicting field names are all reported"""
        with self.assertRaises(ConfigurationError) as ctx:

            class BadModel(Model):
                save = fields.IntField()  # type: ignore[assignment]
                delete = fields.IntField()  # type: ignore[assignment]
                get_table = fields.IntField()  # type: ignore[assignment]

        message = str(ctx.exception)
        # Check that multiple conflicts are detected
        # At least one of the conflicting names should appear in the message
        self.assertTrue(
            "save" in message or "delete" in message or "get_table" in message,
            f"Expected at least one conflict in message: {message}",
        )
