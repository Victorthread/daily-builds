Whose link is your server fetching right now?

Say your invoicing app has a friendly feature. Paste a link to a supplier price list and it imports the prices for you. It works all week. Then someone pastes a link to 169.254.169.254 instead. That is not a supplier. It is an address that lives beside your cloud server and answers questions about the server itself. Your app fetches it, because fetching links is its job, and politely returns the answer.

Here is a quieter version. The pasted link reads supplier.example.net, an ordinary name, nothing to raise an eyebrow. But whoever controls that name points it at 10.0.0.7, an address inside your private network. That is where an admin page sits, one the public was never meant to reach. The name looks public. The destination is not.

Both are the same trick. A pasted link makes your server knock on doors only it can reach, carrying its own trust. Security people call it server side request forgery. I call it letting a stranger choose where your server goes.

Kavort is the small guard I built to stand at that door. It checks a URL before any request is made and answers with a reason you can put in a log.

It starts with the basics. Https on port 443, nothing else by default. A link carrying a username and password inside it gets refused, because that is how a link hides where it really goes. Names like localhost, or anything ending in .internal or .local, never pass.

Then it reads addresses in every costume they wear. 127.0.0.1 is your own machine, and so are 2130706433, 0x7f000001 and 127.1 to the library that finally opens the connection. A checker that only recognises the tidy spelling can be walked around by the untidy ones.

For names, it judges where they point. The name gets resolved and every answer must be a public address. One private answer hiding among public ones still refuses, because your server might pick that one. And if nobody resolved the name, Kavort refuses rather than guessing. A name that has not been checked has not passed.

Redirects get the same treatment at every hop. A public link that quietly redirects inside is a private fetch wearing a public first step.

The honest limit is written in the README. Checking a name and connecting to it are two moments, and DNS can change its answer between them. The strong fix pins the exact address you validated, and keeps internal services unreachable from whatever does the fetching. Kavort is the bouncer, not the building.

What stayed with me: the dangerous part of a link is not how it reads. It is where it lands. Judge the destination, in the form your server will use it, and refuse when you cannot see it clearly.

If your product fetches links people paste, run the demo against your own import box: github.com/Victorthread/daily-builds

#CyberSecurity #SoftwareDevelopment #BuildInPublic
