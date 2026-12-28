# Bus Departures

Two bus services, each from its own stop, via TransportAPI.

Line 1 is always the next bus for service 1 and line 2 the next for service 2. Line 3 is whichever comes after those. A service can cover several route numbers, e.g. 4, 4A.

Both stops are checked at the first check of the day, then one per check in turn. With the default 07:00-09:00 and 5 minutes this uses 25 of the free 30 requests a day.

Page lines: {{bus_departures.bus_1}}, {{bus_departures.bus_2}}, {{bus_departures.bus_3}}
