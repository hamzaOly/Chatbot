"""Administrator routes for the term, holidays, students, families, classes, archive, messages, and accounts."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .archive import Archive
from .auth import NO_STORE, Auth, SignedInUser
from .classes import ClassChanges, Classes
from .families import MAX_SEATS, Families, FamilyError, family_link
from .messages import ConversationInfo, FoundConversations, Messages, RowId
from .posts import last_read
from .student_list import (
    MAX_FILE_BYTES, MAX_PERIOD_NAME, Changes, StudentListError, StudentLists, check_rows, count_sections, read_rows,
)


class PeriodRequest(BaseModel):
    """A term or a holiday."""

    name: str = Field(min_length=1, max_length=MAX_PERIOD_NAME)
    starts_on: date
    ends_on: date


class SeatsRequest(BaseModel):
    seats: int = Field(ge=1, le=MAX_SEATS)


class FamilyRequest(SeatsRequest):
    label: str | None = Field(default=None, max_length=100)
    student_ids: list[int] = Field(default=[], max_length=MAX_SEATS)


class FindRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ConversationSearch(BaseModel):
    # Empty for the conversations that wait longest for an answer.
    name: str = Field(default="", max_length=200)


class AccountRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ChildRequest(BaseModel):
    student_id: int


async def _upload(request: Request) -> bytes:
    """Read the raw file from the request body and stop early when it is too large."""
    content = bytearray()
    async for part in request.stream():
        content += part
        if len(content) > MAX_FILE_BYTES:
            raise StudentListError("file_too_large", "The file is larger than 5 MB.")
    return bytes(content)


def _refused(error: StudentListError | FamilyError) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": error.code}, headers=NO_STORE)


def admin_router(families: Families, classes: Classes, messages: Messages, auth: Auth) -> APIRouter:
    lists = StudentLists(families.cipher, families.names, families.sessions)
    archive = Archive(families)

    def no_store(response: Response) -> None:
        response.headers.update(NO_STORE)

    router = APIRouter(
        prefix="/admin", include_in_schema=False, dependencies=[Depends(auth.require_admin), Depends(no_store)],
    )
    Admin = Annotated[SignedInUser, Depends(auth.require_admin)]

    def change(action, *values) -> JSONResponse:
        try:
            action(*values)
        except (StudentListError, FamilyError) as error:
            raise _refused(error) from None
        return JSONResponse({"done": True}, headers=NO_STORE)

    @router.get("/term")
    def term() -> Any:
        return lists.current_term()

    @router.post("/term")
    def set_term(body: PeriodRequest, admin: Admin) -> Any:
        try:
            lists.set_term(body.name, body.starts_on, body.ends_on, admin.user_id)
        except StudentListError as error:
            raise _refused(error) from None
        return lists.current_term()

    @router.post("/holidays")
    def add_holiday(body: PeriodRequest, admin: Admin) -> Any:
        return change(lists.add_holiday, body.name, body.starts_on, body.ends_on, admin.user_id)

    @router.post("/holidays/{holiday_id}/remove")
    def remove_holiday(holiday_id: RowId, admin: Admin) -> Any:
        return change(lists.remove_holiday, holiday_id, admin.user_id)

    # The file is the raw request body and is never stored.
    @router.post("/students/check")
    async def check(request: Request) -> Any:
        def work(content: bytes) -> dict[str, Any]:
            checked = check_rows(read_rows(content))
            return {
                "problems": checked.problems,
                "sections": count_sections(checked.students),
                "shared_names": checked.shared_names,
                "changes": None if checked.problems else lists.preview(checked.students),
            }

        try:
            return await run_in_threadpool(work, await _upload(request))
        except StudentListError as error:
            raise _refused(error) from None

    @router.post("/students/import")
    async def import_students(request: Request, admin: Admin, expected: Annotated[Changes, Depends()]) -> Any:
        """Save the file only when the changes are still the ones the administrator confirmed."""
        def work(content: bytes) -> None:
            checked = check_rows(read_rows(content))
            if checked.problems:
                raise StudentListError("list_changed", "The file has problems. Check it again.")
            lists.replace(checked.students, expected, admin.user_id)

        try:
            await run_in_threadpool(work, await _upload(request))
        except StudentListError as error:
            raise _refused(error) from None
        return await run_in_threadpool(lists.current_term)

    # Names are sent in the body, so they do not reach access logs.
    @router.post("/students/find")
    def find(body: FindRequest) -> Any:
        try:
            return families.search_students(body.name)
        except FamilyError as error:
            raise _refused(error) from None

    @router.post("/fathers/find")
    def find_fathers(body: FindRequest) -> Any:
        try:
            return families.search_fathers(body.name)
        except FamilyError as error:
            raise _refused(error) from None

    @router.get("/classes")
    def class_overview() -> Any:
        return classes.overview()

    @router.get("/last-read")
    def posts_read() -> Any:
        return last_read(families.sessions)

    @router.get("/archive")
    def archive_choices() -> Any:
        return archive.choices()

    @router.get("/archive/{section_id}/{first}")
    def archived_week(section_id: RowId, first: date) -> Any:
        found = archive.week(section_id, first)
        if found is None:
            raise HTTPException(status_code=404, detail="This section or week is not in the archive.", headers=NO_STORE)
        return found

    @router.post("/classes/check")
    async def check_classes(request: Request) -> Any:
        def work(content: bytes) -> dict[str, Any]:
            checked = classes.check(read_rows(content))
            return {
                "problems": checked.problems,
                "changes": None if checked.problems else classes.preview(checked.classes),
                "without_teacher": checked.without_teacher,
            }

        try:
            return await run_in_threadpool(work, await _upload(request))
        except (StudentListError, FamilyError) as error:
            raise _refused(error) from None

    @router.post("/classes/import")
    async def import_classes(
        request: Request, admin: Admin, expected: Annotated[ClassChanges, Depends()],
    ) -> Any:
        def work(content: bytes) -> None:
            checked = classes.check(read_rows(content))
            if checked.problems:
                raise StudentListError("list_changed", "The file has problems. Check it again.")
            classes.replace(checked.classes, expected, admin.user_id)

        try:
            await run_in_threadpool(work, await _upload(request))
        except (StudentListError, FamilyError) as error:
            raise _refused(error) from None
        return {"done": True}

    @router.get("/families")
    def overview() -> Any:
        return families.overview()

    @router.post("/families")
    def create(body: FamilyRequest, admin: Admin) -> Any:
        try:
            link = families.create(body.seats, body.label, admin.user_id, body.student_ids)
        except FamilyError as error:
            raise _refused(error) from None
        return {"family_id": link.family_id, "link": family_link(link)}

    @router.post("/families/carry-over")
    def carry_over(admin: Admin) -> Any:
        try:
            return families.carry_over(admin.user_id)
        except FamilyError as error:
            raise _refused(error) from None

    @router.post("/families/{family_id}/link")
    def replace_link(family_id: int, admin: Admin) -> Any:
        try:
            link = families.replace_link(family_id, admin.user_id)
        except FamilyError as error:
            raise _refused(error) from None
        return {"family_id": link.family_id, "link": family_link(link)}

    @router.post("/families/{family_id}/unlock")
    def unlock(family_id: int, admin: Admin) -> Any:
        return change(families.unlock, family_id, admin.user_id)

    @router.post("/families/{family_id}/seats")
    def seats(family_id: int, body: SeatsRequest, admin: Admin) -> Any:
        return change(families.set_seats, family_id, body.seats, admin.user_id)

    @router.post("/families/{family_id}/children")
    def add_child(family_id: int, body: ChildRequest, admin: Admin) -> Any:
        return change(families.link_child, family_id, body.student_id, admin.user_id)

    @router.post("/families/{family_id}/children/{student_id}/remove")
    def remove_child(family_id: int, student_id: int, admin: Admin) -> Any:
        return change(families.remove_child, family_id, student_id, admin.user_id)

    @router.post("/families/{family_id}/members/{user_id}/remove")
    def remove_member(family_id: int, user_id: int, admin: Admin) -> Any:
        return change(families.remove_member, family_id, user_id, admin.user_id)

    @router.post("/conversations/find")
    def find_conversations(body: ConversationSearch) -> FoundConversations:
        return messages.find(body.name)

    # Opening is recorded, so it is a change and needs the request's origin.
    @router.post("/conversations/{conversation_id}/open")
    def open_conversation(conversation_id: RowId, admin: Admin) -> ConversationInfo:
        found = messages.review(conversation_id, admin.user_id)
        if found is None:
            raise HTTPException(status_code=409, detail={"code": "no_conversation"}, headers=NO_STORE)
        return found

    @router.post("/accounts/find")
    def find_accounts(body: AccountRequest) -> Any:
        return auth.find_accounts(body.email)

    @router.post("/accounts/{user_id}/delete")
    def delete_account(user_id: int, admin: Admin) -> Any:
        try:
            auth.delete_user(admin.user_id, user_id)
        except (LookupError, PermissionError) as error:
            code = "no_account" if isinstance(error, LookupError) else "own_account"
            raise HTTPException(status_code=409, detail={"code": code}, headers=NO_STORE) from None
        return {"done": True}

    return router
