
from database.database_helpers import add_client, make_client_paying, get_time_payed
from database.database import SQLDB
db = SQLDB()
# db.drop_tables()
# db.create_tables()

# add_client(db, "test_client11")
# print(get_time_since_registered(db, "test_client11"))
# print(validate_client("test_client11"))
# time.sleep(60)
# print(validate_client("test_client11"))
# make_client_paying(db, "test_client11")
# print(validate_client("test_client11"))
# time.sleep(60)
# print(validate_client("test_client11"))

add_client(db, "test_client11")
make_client_paying(db, "test_client11")
print(get_time_payed(db, "test_client11"))
