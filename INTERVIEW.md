# Interview walkthrough: SupportDesk

This is a guided exercise for understanding an AI-assisted portfolio project. Do not memorize claims of independent implementation. Run it, inspect the code, and explain your actual observations.

## Five-minute demo

1. Run the seed command and start the app locally.
2. Sign in as the customer. Search for “Menu” and open that synthetic ticket. Create a new ticket in your own words.
3. Sign out and sign in as the agent. Claim the new ticket; move it from open to in progress, write a comment, then resolve it.
4. Show its timeline and the changing status counts.
5. Open /docs. Explain how a request becomes a validated object, then a database update and JSON response. Run the tests and show the result.

## Seven questions to practice

**What problem does it solve?** A support team needs a clear place to track requests, responsibility and resolution history. The prototype demonstrates that workflow.

**Why FastAPI?** It makes HTTP routes and request validation explicit and automatically generates API documentation. It also gives a beginner a way to test the API without building a second frontend.

**What are the database tables?** Users hold identities, sessions hold hashed tokens and expiration times, tickets hold the issue/state, and events store its history. Customer and assignee IDs refer to users.

**How is a customer's data protected?** The server identifies the user from an expiring token and restricts a customer to tickets with that customer ID. Returning 404 for another customer's ticket avoids exposing its existence. UI controls aren't the security boundary.

**Why use a state machine?** It prevents unreasonable transitions, such as opening a ticket directly into closed. The update checks the previous state to detect conflicting changes.

**How are passwords and tokens stored?** Passwords are salted and hashed using scrypt, not saved as plain text. The random token is returned to the browser, but only its SHA-256 digest is persisted on the server. Logout removes the session.

**What would you improve?** Add rate limiting and safer production session storage, then migrations/PostgreSQL, backups and deployment monitoring. SQLite is adequate for this local demo but has limitations for concurrent writes.

## Your own small implementation task

Do this yourself, using hints only: add an **unassigned** filter to the ticket list.

- Find the `list_tickets()` route in `app/main.py`.
- First decide what parameter the API should accept, and what SQL condition represents an unassigned ticket.
- Add a filter to the dashboard only after the API behaves correctly.
- Write a test: create two tickets, claim one as the agent, and verify that the new filter returns the other ticket only.
- Run the full suite. Record one bug or failed test and what you changed to fix it.

Then practice a 30-second explanation of what *you* changed and why. That is more convincing than claiming another person's or an AI's work as your own.
