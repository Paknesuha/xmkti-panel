"""Kesalahan yang pesannya aman dan berguna untuk ditampilkan ke pengguna."""


class PanelError(Exception):
    status = 400

    def __init__(self, message, status=None):
        super().__init__(message)
        if status:
            self.status = status
