from flask import Blueprint

maps_blueprint = Blueprint(
    'maps',
    __name__,
    template_folder='templates',
    static_folder='../static'
)

from . import routes
