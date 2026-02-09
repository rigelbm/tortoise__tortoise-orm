from __future__ import annotations

from typing import TypedDict

from pydantic import BaseModel, TypeAdapter, ValidationError
from pypika_tortoise import Query

from tests.testmodels import Tournament
from tortoise import Tortoise, fields
from tortoise.connection import connections
from tortoise.contrib import test
from tortoise.contrib.test import SimpleTestCase
from tortoise.exceptions import ParamsError
from tortoise.models import Model
from tortoise.query_api import QueryResult, execute_pypika


class CustomModel(Model):
    id = fields.IntField(pk=True)
    value = fields.TextField()


class CustomRow(BaseModel):
    id: int
    value: str


class CustomRowDict(TypedDict):
    id: int
    value: str


class TestExecutePypikaBasic(SimpleTestCase):
    """Tests basic execute_pypika functionality"""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await Tortoise.init(db_url="sqlite://:memory:", modules={"models": [__name__]})
        await Tortoise.generate_schemas()
        await CustomModel.create(id=1, value="first")
        await CustomModel.create(id=2, value="second")

    async def _tearDownDB(self) -> None:
        await Tortoise.get_connection("default").close()

    async def test_execute_pypika_select_returns_dicts(self) -> None:
        """Test that execute_pypika returns results as dictionaries"""
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id, table.value).where(table.value == "first")

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertEqual(len(result.rows), 1)
        self.assertIsInstance(result.rows[0], dict)
        self.assertEqual(result.rows[0]["id"], 1)
        self.assertEqual(result.rows[0]["value"], "first")

    async def test_execute_pypika_returns_rows_affected(self) -> None:
        """Test that execute_pypika returns rows_affected metadata"""
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id, table.value)

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertIsInstance(result.rows_affected, int)
        self.assertGreaterEqual(result.rows_affected, 0)

    async def test_execute_pypika_update_query(self) -> None:
        """Test that UPDATE queries return rows_affected without result rows"""
        table = CustomModel.get_table()
        query = Query.update(table).set(table.value, "updated").where(table.id == 1)

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertEqual(result.rows, [])
        self.assertEqual(result.rows_affected, 1)

        # Verify the update actually happened
        updated = await CustomModel.get(id=1)
        self.assertEqual(updated.value, "updated")

    async def test_execute_pypika_insert_query(self) -> None:
        """Test that INSERT queries return rows_affected"""
        table = CustomModel.get_table()
        query = Query.into(table).columns(table.value).insert("third")

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertEqual(result.rows, [])
        self.assertEqual(result.rows_affected, 1)

        # Verify the insert actually happened
        count = await CustomModel.filter(value="third").count()
        self.assertEqual(count, 1)

    async def test_execute_pypika_empty_result(self) -> None:
        """Test that queries with no matches return empty rows list"""
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id, table.value).where(table.value == "nonexistent")

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertEqual(result.rows, [])
        self.assertEqual(result.rows_affected, 0)

    async def test_execute_pypika_with_pydantic_model_schema(self) -> None:
        """Test that Pydantic models can be used for result validation"""
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id, table.value).where(table.value == "first")

        result: QueryResult[CustomRow] = await execute_pypika(query, schema=CustomRow)

        self.assertEqual(len(result.rows), 1)
        self.assertIsInstance(result.rows[0], CustomRow)
        self.assertEqual(result.rows[0].id, 1)
        self.assertEqual(result.rows[0].value, "first")

    async def test_execute_pypika_with_pydantic_type_adapter(self) -> None:
        """Test that Pydantic TypeAdapter can be used for result validation"""
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id, table.value).where(table.value == "first")
        adapter = TypeAdapter(dict[str, int | str])

        result = await execute_pypika(query, schema=adapter)

        self.assertEqual(len(result.rows), 1)
        self.assertIsInstance(result.rows[0], dict)
        self.assertEqual(result.rows[0]["id"], 1)

    async def test_execute_pypika_pydantic_validation_error(self) -> None:
        """Test that invalid data raises ValidationError with Pydantic schema"""
        table = CustomModel.get_table()
        # Select value as id to cause validation error
        query = Query.from_(table).select(table.value.as_("id"), table.value)

        with self.assertRaises(ValidationError):
            await execute_pypika(query, schema=CustomRow)


class TestGetTable(SimpleTestCase):
    """Tests for Model.get_table()"""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await Tortoise.init(db_url="sqlite://:memory:", modules={"models": [__name__]})
        await Tortoise.generate_schemas()

    async def _tearDownDB(self) -> None:
        await Tortoise.get_connection("default").close()

    def test_get_table_returns_fresh_instance(self) -> None:
        """Test that get_table() returns a fresh PyPika Table instance with correct name"""
        table1 = CustomModel.get_table()
        table2 = CustomModel.get_table()

        self.assertIsNot(table1, table2)
        self.assertEqual(table1.get_table_name(), table2.get_table_name())
        self.assertEqual(table1.get_table_name(), CustomModel._meta.db_table)


class TestQueryApiMultipleConnections(SimpleTestCase):
    """Tests for multi-database scenarios"""

    async def test_execute_pypika_requires_explicit_connection_with_multiple_dbs(self) -> None:
        """Test that using_db is required when multiple databases are configured"""
        connections._db_config = {"first": {}, "second": {}}
        table = CustomModel.get_table()
        query = Query.from_(table).select(table.id)

        with self.assertRaises(ParamsError) as ctx:
            await execute_pypika(query)

        self.assertIn("multiple databases", str(ctx.exception))

    async def test_execute_pypika_with_explicit_connection(self) -> None:
        """Test that explicit connection selection works with multiple databases"""
        # Setup two database configs
        connections._db_config = {"first": {}, "second": {}}

        # Create a mock connection
        class MockClient:
            query_class = type("QueryClass", (), {"SQL_CONTEXT": None})

            async def execute_query_dict_with_affected(self, query, values=None):
                return [{"id": 1, "value": "test"}], 1

        token = connections.set("second", MockClient())  # type: ignore[arg-type]
        try:
            table = CustomModel.get_table()
            query = Query.from_(table).select(table.id, table.value)
            result: QueryResult[dict] = await execute_pypika(query, using_db=connections.get("second"))

            self.assertEqual(len(result.rows), 1)
            self.assertEqual(result.rows_affected, 1)
        finally:
            connections.reset(token)


class TestQueryApiIntegrationWithBackends(test.TestCase):
    """Integration tests with actual database backends"""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        await Tournament.create(name="Alpha")
        await Tournament.create(name="Beta")

    async def test_execute_pypika_with_real_backend(self) -> None:
        """Test execute_pypika with a real database backend"""
        table = Tournament.get_table()
        query = Query.from_(table).select(table.id, table.name).orderby(table.name)

        result: QueryResult[dict] = await execute_pypika(query)

        self.assertEqual(len(result.rows), 2)
        self.assertEqual(result.rows[0]["name"], "Alpha")
        self.assertEqual(result.rows[1]["name"], "Beta")
