Picture a support inbox on a Monday morning. A customer uploads invoice.pdf and your app accepts it, because the name ends in pdf. Nobody opened the file. The first two bytes inside it say MZ. That is not a document. That is a Windows program wearing a PDF name, now sitting on your server.

Here is a second one. Someone uploads photo.png to a profile page. The name says picture. The file opens with a script tag. If your app serves that file back to other customers the wrong way, their browsers can run what the uploader wrote.

Both uploads passed the check most apps actually run. Does the name end with an allowed extension? The extension is the part the uploader controls most easily. Renaming a file takes a second and changes nothing inside it.

Dovran is the small guard I built for that moment. It trusts bytes, not filenames.

Every format announces itself in its first few bytes. PNG, JPEG, PDF and zip files each start with a known signature, and so do Windows and Linux programs. Dovran reads that signature, then compares it with what the name claims. Name says PDF, bytes say program, upload refused. Plain reason, safe to log, nothing stored.

It also looks for active content hiding inside, because a script tag or a line of PHP has no business in an invoice. It refuses names that carry a path, a null byte, a hidden dot or a double extension. And it opens zip files in memory before anyone unzips them on disk, so an entry that climbs out of its folder, a program tucked inside, or a small upload that expands into a gigabyte gets stopped at the door.

Accepted files get a stored name Dovran generates from the contents. The uploader's filename never reaches your disk or your URLs. Same file, same name, so duplicates are easy to spot.

The honest limit is in the README. This is not an antivirus, and a clean verdict does not prove a file is safe. You still store uploads away from anything that executes, serve them carefully and scan them. Dovran is the first door, not the whole building.

But that first door is cheap, and it closes the oldest trick in uploads. Stop asking the uploader what they sent you. Read the bytes and decide for yourself.

Try it against the upload button in your own app and tell me what it catches: github.com/Victorthread/daily-builds

#CyberSecurity #WebDevelopment #BuildInPublic
