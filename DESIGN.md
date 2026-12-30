# Design

## Architecture

BookStack is a stateless HTTP API. FastAPI exposes validated JSON endpoints and generated OpenAPI documentation. SQLAlchemy maps the domain to a relational database. SQLite provides zero-configuration local use; a PostgreSQL URL can be supplied for a multi-worker deployment. The application is divided around authentication, catalogue, circulation, and staff operations, with shared database and authorization dependencies.

## Data model

- **users**: unique normalized email, name, password hash, role (`student` or `staff`), and active flag.
- **books**: bibliographic record (unique ISBN, title, author, optional department/year).
- **copies**: physical copy identified by unique barcode and linked to one book.
- **loans**: borrower, copy, borrow/due timestamps, and nullable return timestamp. A loan with no return timestamp is active.

Availability is computed from physical copies minus copies with active loans. Tracking copies separately preserves item-level circulation and prevents catalogue quantity from being confused with borrowing history. Historical loans remain after return.

## API and authorization

Bearer tokens are HMAC-signed and expire after 24 hours. Passwords are stored using salted scrypt hashes. Students can browse the public catalogue and access their own loans. Only students can borrow; the borrower or a staff member can return a loan. Staff can create and update titles, add copies, inspect all loans, and delete a title only when it has no loan history. Student registration cannot set its own role; staff accounts are provisioned through the one-time bootstrap command.

The API returns conventional HTTP errors: `401` for missing/invalid authentication, `403` for role/ownership violations, `404` for missing records, `409` for duplicate or invalid state transitions, and `422` for invalid request data.

## Key decisions and assumptions

- A student may hold at most five active loans; a loan lasts 14 days by default. Both are policy constants/configuration and can be changed.
- Reservations, fines, renewals, notifications, and university SSO are outside the initial scope.
- Search is case-insensitive substring matching on title, author, and ISBN. The API offers pagination to bound responses.
- Staff manage titles and add copies. Copy removal is omitted because removing a physical item with circulation history needs a formal deaccession workflow.
- SQLite and `create_all` make local startup simple. The Render free deployment uses SQLite on ephemeral storage to avoid paid services; data can reset on restart, spin-down, or redeploy. Production deployments should use Alembic migrations and PostgreSQL for persistent data and stronger concurrent transaction behavior.
- The API uses a signed bearer token rather than a JWT dependency; tokens contain only a user ID and expiry and are authenticated with a constant-time HMAC comparison. Deployments must replace the development secret and use TLS.

## Schema lifecycle

`Base.metadata.create_all()` creates the initial schema when the service starts. This is suitable for the initial prototype and tests. For ongoing production changes, adopt Alembic and preserve reviewed, versioned migrations rather than relying on startup schema creation.
