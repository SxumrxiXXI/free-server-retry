# free-server-retry

Asks a cloud account for one always-free server every ten minutes, day and night, until the provider has room, then
stops. The account's details are repository secrets; the log shows only "no room yet" or "CREATED".
