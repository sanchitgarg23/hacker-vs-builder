"Market" is an online marketplace where many small shops sell to many buyers.

What people can do:

- **Accounts.** Everybody has the same kind of account, with a profile, an address book, notifications, a wishlist, a wallet and loyalty points. Support staff and admins get their role from the person who runs the server (`python -m app.staff DATABASE EMAIL ROLE`).
- **Shops.** Anybody can open a shop. A shop has a team with an owner, managers and packers. People join by invitation, and the owner can hand the shop over. Managers look after products, prices, coupons, shipping rates and warehouses. Packers handle stock, parcels and returns. Everything about the shop's own money is for the owner.
- **Products.** A product has a description with light markup and one or more variants with their own price, weight and SKU. Shops can import products as CSV. Buyers search, read and write reviews, and ask questions.
- **Stock.** A shop keeps stock in several warehouses. Goods are received, counted, written off and moved between warehouses. Every change is written down.
- **Buying.** A cart can hold goods from several shops. The order is split into one part for each shop. Coupons come from a shop or from the marketplace. Goods are held for a buyer who has ordered but not paid yet, for 30 minutes.
- **Paying.** Buyers pay with points, their wallet and a card, in any mix. Payments are simulated: `card-ok` always works and `card-declined` never does. After a declined card, the buyer can try again. Gift cards are bought with a card and fill a wallet.
- **Sending.** A shop sends its part in one or more parcels. The buyer says when a parcel has arrived; after two weeks it counts as arrived. When all of a part has arrived, the shop gets its money, minus a commission, and the buyer earns points.
- **When something goes wrong.** What has not been sent can be cancelled by the buyer or the shop. Buyers can send goods back for 30 days. A shop can pay back a part of the price as an apology. If the two sides do not agree, the buyer opens a dispute, and neutral support staff decide it.
- **Reports.** Shops see sales, a stock list with saved views, a diary, monthly statements, invoices and CSV links for spreadsheets. Owners ask for payouts to their bank account. Admins see an overview, suspend shops, set commissions and check the books.

What the marketplace promises:

- Money never appears or disappears. What buyers pay is what shops, refunds and fees receive.
- A shop never sells more than it has.
- Nobody sees or changes what is not theirs.
- Repeating a request never does its work twice.
- A step that fails leaves nothing half done.
- Lists, reports and pages show what is really there.
