Inkwell Prints: an online print shop. Customers upload pictures, order prints on paper and pay by card. Payments are simulated: there is no real bank and there are no real cards.

People
- Everybody who signs up is a customer. The person who runs the server makes staff with `python -m app.staff DATABASE EMAIL staff`.

Pictures
- A picture is a PNG or JPEG file of at most 5 MB, with sides from 100 to 10,000 pixels. A customer can keep 50 pictures.
- Pictures are private. Only their owner sees them, and the staff see the pictures of paid orders, because they print them.
- The owner can share a picture with a link. It works for 7 days, or until the owner turns it off or makes a new one. Whoever has the link can look at the picture.
- The owner can rename a picture and delete it, but not while it is part of an order that is still open.

Prints and prices
- There are four sizes, on matte or glossy paper. Glossy costs $0.20 more for each print. A picture needs enough pixels for the size.
- 25 or more copies in one line are 10% cheaper, 100 or more are 20% cheaper.
- Staff change prices and make discount codes: a percentage or an amount off the prints, with a smallest order value and an end date. Each customer can use a code for one order. If that order is cancelled, the code can be used again.
- Shipping costs $4.90. It is free when the prints cost $40 or more after all discounts.

Orders
- An order has up to 30 lines, each with a picture, a size, a paper and 1 to 500 copies. It keeps the prices of the moment it was placed or last changed.
- An order is unpaid, paid, printing, sent or cancelled. The customer can change it until it is paid and cancel it until it is printed. Staff can cancel it until it is sent. A cancelled order is paid back in full.
- Staff see the paid orders, print them and send them.

Payments
- Customers pay with a card number, an expiry date and a security code. The simulated bank accepts every valid card number, but it always declines 4000 0000 0000 0002. After a declined card the customer can try again.
- The page sends the total that the customer saw. If the order has changed since then, nothing is paid.
- Customers can save a card for the next time and remove it again.
- A request can carry an `Idempotency-Key`. Sending the same request again with the same key gives the same answer and does nothing twice.
- When prints arrive damaged, staff pay back a part or all of what was paid.
- Every paid order has a receipt. Staff see the takings of each day: what came in, what was paid back and the difference.
