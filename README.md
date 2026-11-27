# free-server-retry

Asks a cloud account for one always-free server every ten minutes until the provider has room, then does nothing.
The account's details are repository secrets; the log shows only "no room yet" or "CREATED".
