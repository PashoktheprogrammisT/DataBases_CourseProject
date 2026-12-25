from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.db import ROOT

pages = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=ROOT / "app/templates")


@pages.get("/")
def home(request: Request):
    return templates.TemplateResponse(request, "cabinet.html")


@pages.get("/dispatcher")
def dispatcher():
    return RedirectResponse("/")
