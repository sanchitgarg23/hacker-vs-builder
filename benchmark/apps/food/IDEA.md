Quick Bites: a site for ordering food from local restaurants, with menus, coupons and order status. No real payments: customers pay the courier.

People
- There are three roles. Everybody who signs up is a customer. The person who runs the server gives the roles restaurant and courier with `python -m app.staff`.

Restaurants
- A restaurant account can run one or more restaurants, and changes only its own: details, menu, coupons and orders.
- Opening hours are in UTC and can go past midnight, like 18:00 to 02:00. The same time twice means open all day. A closed or paused restaurant takes no orders.

Orders
- An order has dishes from one restaurant, an address and an optional note. The dishes must reach the restaurant's minimum. The delivery fee comes on top.
- The steps are placed, accepted, ready, on the way, delivered. The restaurant accepts or rejects an order and says when it is ready.
- The customer can change the dishes or cancel until the restaurant accepts. A changed order follows the same rules as a new one, with today's prices.
- Customers see only their own orders. The restaurant sees the customer's name, the dishes and the note, but not the address. It can print a kitchen ticket.

Coupons
- Each restaurant makes its own coupons: a percentage or a fixed amount off the dishes, never off the delivery fee. A coupon can have a minimum order, an end date and a highest number of uses.
- A customer can use each coupon once. A cancelled or rejected order gives the use back.

Couriers
- Couriers see orders that are ready, pick them up and deliver them, at most 3 at a time. Only the courier who picked up an order can mark it as delivered.
- The address is shown only to that courier, and only while the order is on the way.

After delivery the customer can rate the order once. Ratings are public and without names.
