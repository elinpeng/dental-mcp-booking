"""Test that the three MCP tools work through a real MCP client session."""

import asyncio

from mcp import Client

from dental_booking.server import create_server

TOOLS = {"check_available_appointments", "book_appointment", "cancel_appointment"}


def test_mcp_tools_work_end_to_end(seeded, settings, now):
    """List the tools, then check, book, double-book, and cancel through the MCP protocol."""
    server = create_server(settings, clock=lambda: now)  # fixed clock for stable results

    def free_slots(result) -> list[dict]:
        return [s for day in result.structured_content["days"] for s in day["slots"]]

    async def session():
        async with Client(server) as client:
            # 1. The server advertises exactly the three tools, with their inputs.
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == TOOLS
            assert tools["check_available_appointments"].input_schema["required"] == ["year", "week"]
            assert "dentist" in tools["check_available_appointments"].input_schema["properties"]
            assert tools["book_appointment"].input_schema["required"] == [
                "slot_id", "patient_name", "patient_email",
            ]
            assert tools["cancel_appointment"].input_schema["required"] == ["booking_id", "patient_email"]

            # 2. Check availability: 7 days, Monday to Sunday.
            week = await client.call_tool("check_available_appointments", {"year": 2026, "week": 34})
            assert not week.is_error
            assert [d["weekday"] for d in week.structured_content["days"]] == [
                "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
            ]
            slot = free_slots(week)[0]

            # 3. Book it.
            booked = await client.call_tool(
                "book_appointment",
                {"slot_id": slot["slot_id"], "patient_name": "Maya Testsson",
                 "patient_email": "maya.testsson@example.com"},
            )
            assert not booked.is_error
            booking_id = booked.structured_content["booking_id"]
            assert booked.structured_content["status"] == "confirmed"
            week = await client.call_tool("check_available_appointments", {"year": 2026, "week": 34})
            assert slot not in free_slots(week)

            # 4. Errors come back as MCP error results with a readable message.
            again = await client.call_tool(
                "book_appointment",
                {"slot_id": slot["slot_id"], "patient_name": "Olle Provsson",
                 "patient_email": "olle.provsson@example.com"},
            )
            assert again.is_error and "already booked" in again.content[0].text

            real_email = await client.call_tool(
                "book_appointment",
                {"slot_id": slot["slot_id"], "patient_name": "Olle Provsson",
                 "patient_email": "olle@mail.invalid"},
            )
            assert real_email.is_error and "example.com" in real_email.content[0].text

            bad_week = await client.call_tool("check_available_appointments", {"year": 2026, "week": 54})
            assert bad_week.is_error and "does not exist" in bad_week.content[0].text

            wrong_type = await client.call_tool("check_available_appointments", {"year": "abc", "week": 1})
            assert wrong_type.is_error  # rejected by the tool's input schema

            # 5. Cancelling needs the right email; then the slot is free again.
            denied = await client.call_tool(
                "cancel_appointment",
                {"booking_id": booking_id, "patient_email": "olle.provsson@example.com"},
            )
            assert denied.is_error and "No booking found" in denied.content[0].text

            cancelled = await client.call_tool(
                "cancel_appointment",
                {"booking_id": booking_id, "patient_email": "maya.testsson@example.com"},
            )
            assert not cancelled.is_error
            assert cancelled.structured_content["status"] == "cancelled"
            week = await client.call_tool("check_available_appointments", {"year": 2026, "week": 34})
            assert slot in free_slots(week)

    asyncio.run(session())
