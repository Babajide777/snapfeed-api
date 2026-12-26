"""Authorisation rules: who may do what to which resource. One module per resource.

Kept apart from services so every rule lives in one place and can grow (moderators,
admins, shared ownership) without touching the business logic that calls it.
"""
