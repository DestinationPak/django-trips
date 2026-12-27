# Security Policy

## Supported Versions

Only the latest published release on [PyPI](https://pypi.org/project/django-trips/)
receives security fixes. There is no long-term-support branch at this stage.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for a security vulnerability.

Email awaisdar001@gmail.com instead, with a description of the issue, steps to
reproduce it, and its potential impact.

This is a small, single-maintainer project - please allow a few days for an
initial response. Once a report is confirmed, a fix will be released as a new
PATCH version (or MINOR if a behavior change is unavoidable) and credited in
`CHANGELOG.md`, unless you ask to remain anonymous.

## Scope

`TripBooking` stores personal data: a guest's name, email and phone number. It stays
after the guest's user account is deleted. The README explains how to clear it.

In scope: this package's own rules giving out or changing the wrong data, such as
`TripBooking.objects.matching_guest()` returning another guest's booking.

Not in scope: the package not checking who is signed in or who may manage a
`Host`. It has no views or endpoints, so the project that installs it decides that.
