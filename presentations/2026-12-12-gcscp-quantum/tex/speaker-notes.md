# Speaker notes

## 01 — (untitled)

Promise and roadmap: the challenge, the standards, the plan.  And one promise --- by the end you can explain this to a boss, a board, or your mum. If you can explain it, you can fund it.

## 02 — (untitled)

A toy key you can check on paper: $61\times53=3233$.  This is exactly what sits inside the padlock: your browser checks three signatures before it shows you a page --- leaf certificate, intermediate, root --- often three different algorithms, and none of them can be reversed.  Multiplying is free. Factoring 3233 takes a moment; factoring a 617-digit number takes longer than the universe has existed. Shor 1994: a quantum computer does that same job in hours.  One correction, because it is the most common misconception in the room: this breaks public-key cryptography. It does not break AES. Grover gives a quadratic speed-up, and the measured cost with error correction is so high that NIST still approves AES-128. Public keys break; AES-256 does not.

## 03 — (untitled)

This is the retroactive turn. An attacker records the connection now, cannot read it, files it away, and comes back when the machine is bigger. Apple's wording: they "collect large amounts of today's encrypted data and file it all away for future reference."  Two sentences that carry the whole talk. The NCSC's: a quantum computer lets an attacker "read information that has been encrypted in the past, and forge information in the future." Reading is confidentiality. Forging is signatures. They are two different migrations, and the second one is harder.  Honesty check, because this room does not do hype: the NSA says adversaries are investing in harvest-now-decrypt-later today. Europol says there is no clear evidence it is happening systematically at scale. Both are assessments. Plan on the one that costs you nothing to plan for.  And the arithmetic: a patient record has to stay secret thirty years; the machine is about twelve years away. The record outlives the lock.

## 04 — (untitled)

Two honest caveats.  The estimate keeps falling: twenty million noisy qubits in 2021, under a million and under a week by May 2025. A factor of twenty in four years.  But do not picture a bigger laptop. A quantum computer is a specialised device, like a GPU is for graphics --- a single 150-qubit cryostat costs about five million dollars, most of it wiring, and a million-qubit machine means several fridges, a building, and roughly a megawatt.  Hardware has not followed the paper: 100 to 1,200 physical qubits today, no fault-tolerant machine. Experts put the odds at 28 to 49 percent by 2035.  So do not argue about the date. Plan against the deadline.

## 05 — (untitled)

The maths is done for the two functions you need.  ML-KEM agrees a key --- it replaces the Diffie-Hellman part of the TLS handshake. ML-DSA signs --- it replaces RSA and ECDSA in certificates and code signing. SLH-DSA signs too, slowly, on a different foundation, and exists as the backup.  All three were final on 13 August 2024 and have not changed; the errata are typographical. FN-DSA (FIPS 206) and HQC (FIPS 207) are not drafts yet --- do not claim them.  And it is already deployed where it is easy: Cloudflare reports 71 percent of human traffic using ML-KEM in October 2026, but only 18 percent of origins. That gap is the next slide's problem.  Two clocks worth saying out loud: key agreement can be upgraded now and re-keyed quickly; certificates and signatures are slower to deploy and only break at Q-day. Most organisations need two migrations, not one.

## 06 — (untitled)

Two families, and the point is not the mathematics --- it is that they are independent bets.  Lattices give you small, fast keys and signatures; that is why ML-KEM is what your browser is already using.  Hash-based signatures are big and slow, but they rest on almost nothing except that hashes are one-way. Lamport and Merkle showed in 1979 that you can sign with nothing else. That is the parachute.  Google Cloud KMS sells both from one API, which is the honest way to think about it: you are buying two different hard problems, not two products.

## 07 — (untitled)

Size is the migration's tax. An elliptic-curve signature is 64 bytes; ML-DSA-65 is 3,309; SLH-DSA is 7,856. That is 52 and 123 times larger.  Fine attached to an email. Not fine where space is fixed. The clearest example: an electronic passport chip holds about 32 kilobytes of signed data, and a strong hash-based signature runs to around 50 kilobytes --- it physically does not fit. A lattice signature does, at about 14 kilobytes. That is why the family you choose depends on the device, not on taste.  Same story in DNSSEC, where the answer must fit one UDP packet, and in firmware and smart cards. TLS is the visible ten percent.

## 08 — (untitled)

The clock is not metaphorical. NIST IR 8547 is final: RSA and elliptic curve are deprecated after 2030 and disallowed after 2035. The EU, the UK and Australia use the same window.  And the first deadline is already behind us: under OMB memo M-26-15, every US federal agency had to submit a post-quantum migration plan by 22 October 2026. That is what "real" looks like --- paperwork with dates on it.  Then the arithmetic. A large organisation needs twelve to fifteen years. Start in 2026 and you finish in 2038, three years past the disallowance date. That is the argument: arithmetic, not fear.

## 09 — (untitled)

Six steps, and the first costs nothing.  One: find your cryptography. And here is the uncomfortable number --- in the 2026 PKI research only about a third of enterprises had a complete, current certificate inventory, and one in six did not know how many certificates they had. You cannot migrate what you cannot count.  Two: rank by exposure, not convenience. Three: make it agile before you make it post-quantum --- keys in configuration, one library, a rollback you have tested.  Four: go hybrid --- two locks on one door, and the attacker must break both. Five: test at scale; the failures are operational. Six: govern it.

## 10 — (untitled)

Ninety days: an inventory and a named owner. Twelve months: hybrid key exchange on your most exposed internet-facing service. Thirty-six months: a funded, dated plan for everything else.  That is not a moonshot. It is a migration --- and migrations are boring. Boring is what success looks like.

## 11 — (untitled)

Bring it back to the hospital. That file is still out there, on someone else's disk. You cannot un-copy it. What you can do is shorten the window in which it is worth reading.  So the ask, this week. Write down the five secrets that must stay secret longest. Find out what protects them. Find out who owns that protection.  If you can answer those three questions you are ahead of most organisations on earth; if you cannot, you have just found your first project, and it cost nothing.  And for the people building a career here: this is a hiring market already. Citi posted a post-quantum architect role in November 2026 with a band of $113,840 to $170,760. The number of people who understand both the mathematics and the migration is small, and that gap is open now.  The countdown is not a countdown to disaster. It is a countdown to a deadline --- and deadlines are the one thing security people know how to meet.
