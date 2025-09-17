import os
import psycopg2
from psycopg2 import sql
import stripe
from dotenv import load_dotenv
load_dotenv()
stripe.api_key = os.environ.get("STRIPE_API_KEY")
DB_NAME = os.environ.get("DB_NAME")
DB_USER = os.environ.get("DB_USER")
DB_PASSWORD = os.environ.get("DB_PASSWORD")
DB_HOST = os.environ.get("DB_HOST")
DB_PORT = os.environ.get("DB_PORT")
sessionIds = []
Payment_intent_Values = []
    
def fetch_payment_intents():
    """
    Fetches payment_intent IDs for customers who signed up in the last 7 days
    and have a NULL attribution_lead_source, using a single efficient query.
    """
    if not all([DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT]):
        raise ValueError("Please set all required database environment variables.")

    conn = None
    
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD, host=DB_HOST, port=DB_PORT
        )
        # print("✅ Connection successful!")
        
        with conn.cursor() as cur:
            # This single JOIN query is much more efficient
            query = sql.SQL("""
                SELECT t.stripe_checkout_session_id
                FROM {transactions_table} t
                JOIN {customers_table} c ON t.customer_id = c.id
                WHERE c.attribution_lead_source IS NULL
                  AND c.created_at >= NOW() - INTERVAL '7 days'
                  AND t.stripe_checkout_session_id IS NOT NULL;
            """).format(
                transactions_table=sql.Identifier("transactions"),
                customers_table=sql.Identifier("customers")
            )
            
            # print("Executing efficient query to fetch all matching payment intents...")
            cur.execute(query)
            
            # Fetch all results from the single query
            results = cur.fetchall()
            
            if not results:
                print("⚠️ No matching transactions found for the specified customer conditions.")
                return []

            # Use a list comprehension to extract the payment intent from each row
            sessionIds = [row[0] for row in results]
            
            # print(f"✅ Fetched {len(sessionIds)} session intent IDs.")

    except psycopg2.Error as e:
        print(f"❌ Database error: {e}")
        
    finally:
        if conn is not None:
            conn.close()
            # print("Connection closed.")
            
    return sessionIds

def get_custom_fields_from_session(session_id: str):
    """
    Retrieves a Payment Intent from Stripe and extracts its custom fields value.
    """
    if not stripe.api_key:
        raise ValueError("STRIPE_API_KEY is not set.")
    if not session_id or not session_id.startswith("cs_"):
        print("❌ Invalid Checkout Session ID.")
        return None

    # print(f"🔄 Retrieving Checkout Session: {session_id}")
    try:
        retrieved_session = stripe.checkout.Session.retrieve(session_id)

        custom_fields = retrieved_session.get('custom_fields')
        
        if not custom_fields:
            print("No custom fields found on this session.")
            return None

        # print("✅ Custom fields retrieved successfully!")
        return {
            "payment_intent": retrieved_session.get('payment_intent'),
            # //payment intent id 
            "custom_fields_value": custom_fields[0]['dropdown']['value']
            # value
        }

    except stripe.error.StripeError as e:
        print(f"❌ Stripe API Error: {e}")
        return None

if __name__ == "__main__":
    # data = get_custom_fields_from_session('cs_live_b17WCgIBTHlqh2cXKFbki3xazwVYH6SPy4U2LE5O2Jml0MS4Jih9eG7lEQ')
    sessionIds = fetch_payment_intents()
    for sessionId in sessionIds:
        data = get_custom_fields_from_session(sessionId)
        Payment_intent_Values.append(data)
        # print(data)
        # print()
        # print()
        # print()

for item in Payment_intent_Values:
    print(item)
    print()
    print()
    print()
# payment intent id and value
# 