"""Consistent JSON envelope for every API response."""
from flask import jsonify


def ok(data=None, status: int = 200):
    return jsonify({"success": True, "data": data}), status


def error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status
