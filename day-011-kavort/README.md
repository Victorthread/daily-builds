# Day 011: Kavort

Check a URL before your server fetches it.

**The scene:** take an example invoicing app with a friendly feature.
Paste a link to a supplier price list and the app imports it for you.
Most links are ordinary. Then someone pastes
`https://169.254.169.254/latest/meta-data/` instead. That address is
not on the public internet. It is a service that lives beside your
cloud server and answers questions about the server itself. Your app
fetches it happily, because fetching links is its job, and hands the
answer back.

A second example needs no strange address at all. The link reads
`https://supplier.example.net/price-list`, a normal looking name. But
whoever controls that name points it at 10.0.0.7, an address inside
your private network, where an admin page sits that the public was
never meant to reach. The name looks public. The destination is not.

This trick has a name, server side request forgery, and the plain
version matters more: a pasted link can make your server knock on
doors only it can reach, carrying its own trust. Kavort stands at that
door and says yes or no, with a reason, before any request is made.

## Run it

```bash
python3 kavort.py
python3 kavort.py --json
python3 kavort.py https://169.254.169.254/latest/meta-data/
python3 kavort.py https://example.com/invoice/1042 --resolve 93.184.216.34
```

No installs, no network. Python 3.10+ standard library only. The demo
uses stand in DNS answers and says so. It allows one ordinary invoice
link and refuses the metadata address, a name resolving inside, a name
with one private answer among public ones, a disguised loopback
address, and a link on an unusual port.

## Use it in code

```python
from kavort import Policy, check_url

def resolver(host):
    return [str(info[4][0]) for info in socket.getaddrinfo(host, 443)]

decision = check_url(pasted_link, resolver=resolver)
if decision.allowed:
    fetch(pasted_link)          # then check every redirect the same way
else:
    log(decision.report())      # why we refused, in plain words
```

## How it decides

1. **Scheme and port first.** Https on port 443 by default. A link
   asking your server to open a file, or to knock on port 8443, is
   refused before anything else is considered. Usernames and
   passwords inside the URL are refused too. That is how a link hides
   where it really goes.
2. **Internal names are internal.** localhost, anything ending in
   .local, .internal, .corp and their cousins never pass, whatever
   DNS claims.
3. **Addresses are read in every costume.** 127.0.0.1 is loopback,
   and so are 2130706433, 0x7f000001, 0177.0.0.1 and 127.1 to the
   library that finally opens the socket. An IPv4 address inside an
   IPv6 coat gets unwrapped. Private, loopback, link local, reserved
   and multicast space all refuse.
4. **Names are judged by where they point.** A hostname must be
   resolved, and every answer must be public. One private answer
   among public ones still refuses, because the socket may pick that
   one. No resolver, no fetch: a name that has not been checked is
   not a name that has passed.
5. **Redirects get the same check, every hop.** A public link that
   redirects inside is a private fetch wearing a public first step.
   There is a hop limit, and a drop from https to http refuses.

An allow list of exact hosts or domain suffixes can narrow things
further, which is the right setting when you already know whose links
your server should fetch.

## Honest limits

Kavort checks. It does not fetch, and it cannot close the gap between
checking a name and connecting to it. DNS can answer one way for the
check and another way a second later, a trick called rebinding. The
strong fix is to connect to the exact address you validated, pinning
it for that request, and to keep your internal services unreachable
from the fetching process in the first place. Treat Kavort as the
bouncer, not the building.

It also says nothing about whether a public page is safe to trust
once fetched. A public link can still carry hostile content. That is
a different guard, for a different day.

## What I learned

The dangerous part of a link is not how it reads. It is where it
lands. Every check that only reads the text of a URL can be walked
around by a name that resolves somewhere else, or an address written
in a costume the checker does not recognise. So the rule I took from
building this: judge the destination, in the form the socket will
use it, and refuse when you cannot see it clearly.

## Tests

21 tests in `tests/test_kavort.py`, covering public hosts and
addresses allowed, the metadata address, loopback and private
literals, IPv4 mapped IPv6, disguised addresses in decimal, hex,
octal and short form, names resolving private, one private answer
among public ones, missing or failing DNS, internal names, scheme
and port rules, credentials in the URL, suspect host shapes, allow
lists, redirect chains including a hop inside, and the demo scenes.
