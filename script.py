import os
import json
import psycopg2
from psycopg2 import sql
import stripe
from dotenv import load_dotenv

# --- SETUP AND CONFIGURATION ---
load_dotenv()
stripe.api_key = os.environ.get("STRIPE_API_KEY")
DB_NAME = os.environ.get("DB_NAME")
DB_USER = os.environ.get("DB_USER")
DB_PASSWORD = os.environ.get("DB_PASSWORD")
DB_HOST = os.environ.get("DB_HOST")
DB_PORT = os.environ.get("DB_PORT")

# Define constants for all your filenames
CACHE_FILENAME = "stripe_data_cache.json"
GROUPED_OUTPUT_FILENAME = "grouped_output.json"
FINAL_RESULT_FILENAME = "final_result.json"

# --- DATABASE AND API FUNCTIONS ---

def fetch_payment_intents():
    """
    Fetches checkout session IDs from the database for recent customers
    with a NULL attribution_lead_source.
    """
    if not all([DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT]):
        raise ValueError("Please set all required database environment variables.")

    conn = None
    session_ids = []
    try:
        conn = psycopg2.connect(
            dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD, host=DB_HOST, port=DB_PORT
        )
        with conn.cursor() as cur:
            query = sql.SQL("""
                SELECT t.stripe_checkout_session_id
                FROM {transactions_table} t
                JOIN {customers_table} c ON t.customer_id = c.id
                WHERE c.attribution_lead_source IS NULL
                  AND t.stripe_checkout_session_id IS NOT NULL;
            """).format(
                transactions_table=sql.Identifier("transactions"),
                customers_table=sql.Identifier("customers")
            )
            cur.execute(query)
            results = cur.fetchall()
            
            if not results:
                print("⚠️ No matching transactions found for the specified conditions.")
                return []

            session_ids = [row[0] for row in results]
            
    except psycopg2.Error as e:
        print(f"❌ Database error: {e}")
    finally:
        if conn is not None:
            conn.close()
    return session_ids

def get_custom_fields_from_session(session_id: str):
    """
    Retrieves a Checkout Session from Stripe and extracts key details.
    """
    if not stripe.api_key:
        raise ValueError("STRIPE_API_KEY is not set.")
    if not session_id or not session_id.startswith("cs_"):
        print(f"❌ Invalid Checkout Session ID provided: {session_id}")
        return None

    try:
        retrieved_session = stripe.checkout.Session.retrieve(session_id)
        custom_fields = retrieved_session.get('custom_fields')
        
        if not custom_fields:
            return None

        return {
            "email": retrieved_session.get('customer_details', {}).get('email'),
            "creation": retrieved_session.get('created'),
            "payment_intent": retrieved_session.get('payment_intent'),
            "custom_fields_value": custom_fields[0]['dropdown']['value']
        }
    except stripe.error.StripeError as e:
        print(f"❌ Stripe API Error for session {session_id}: {e}")
        return None

# --- DATA PROCESSING AND GROUPING ---

def get_payment_details_with_caching():
    """
    Fetches payment details, using a local cache to avoid repeated API calls.
    """
    if os.path.exists(CACHE_FILENAME):
        print(f"✅ Found cache file ('{CACHE_FILENAME}'). Loading data from disk...")
        with open(CACHE_FILENAME, 'r') as f:
            return json.load(f)
    else:
        print(f"❌ Cache file not found. Fetching new data...")
        session_ids = fetch_payment_intents()
        if not session_ids:
            return []
            
        payment_details = []
        print(f"🔄 Retrieving details for {len(session_ids)} sessions from Stripe...")
        for session_id in session_ids:
            data = get_custom_fields_from_session(session_id)
            if data:
                payment_details.append(data)
        
        print(f"💾 Saving {len(payment_details)} raw results to '{CACHE_FILENAME}' for next time...")
        with open(CACHE_FILENAME, 'w') as f:
            json.dump(payment_details, f, indent=2)
            
        return payment_details

def group_transactions_by_email(payment_intent_list):
    """
    Groups a list of payment intent objects by email and sorts their transactions.
    """
    grouped_data = {}
    for item in payment_intent_list:
        raw_email = item.get('email')
        # Safely convert email to lowercase
        email = raw_email.lower() if raw_email else None

        if not email:
            continue

        transaction_details = {
            'creation': item['creation'],
            'payment_intent': item['payment_intent'],
            'custom_fields_value': item['custom_fields_value']
        }
        
        if email not in grouped_data:
            grouped_data[email] = []
        
        grouped_data[email].append(transaction_details)

    final_list = []
    for email, transactions in grouped_data.items():
        sorted_transactions = sorted(transactions, key=lambda t: t['creation'])
        final_list.append({
            'email': email,
            'transactions': sorted_transactions
        })
    return final_list

def select_final_transaction(grouped_data):
    """
    From a list of email-grouped transactions, selects the final transaction to keep for each email.

    The logic is:
    1. For each email, find the transaction with the earliest 'creation' date that has a non-null 'custom_fields_value'.
    2. If all transactions for an email have a null 'custom_fields_value', select the one with the earliest 'creation' date.
    """
    final_result = []
    for group in grouped_data:
        email = group['email']
        # Transactions are already sorted by creation date
        transactions = group['transactions']

        # Default to the first transaction (earliest creation)
        chosen_transaction = transactions[0]

        # Find the first transaction with a non-null custom_fields_value
        for transaction in transactions:
            if transaction.get('custom_fields_value') is not None:
                chosen_transaction = transaction
                break  # Found the one we want, so we stop

        # Format the final result as requested
        final_result.append({
            'email': email,
            'creation': chosen_transaction['creation'],
            'payment_intent': chosen_transaction['payment_intent'],
            'custom_fields_value': chosen_transaction['custom_fields_value']
        })
    return final_result

# --- MAIN EXECUTION ---

if __name__ == "__main__":
    # 1. Get all payment details, using the cache if available
    all_payment_data = get_payment_details_with_caching()

    if all_payment_data:
        # 2. Group the data by email
        grouped_data = group_transactions_by_email(all_payment_data)

        # 3. Save the intermediate grouped data to a file
        print(f"\n💾 Saving intermediate grouped results to '{GROUPED_OUTPUT_FILENAME}'...")
        with open(GROUPED_OUTPUT_FILENAME, 'w') as f:
            json.dump(grouped_data, f, indent=2)

        # 4. Select the final transaction for each email based on the specified logic
        final_data = select_final_transaction(grouped_data)

        # 5. Save the final result to a separate output file
        print(f"\n💾 Saving final results to '{FINAL_RESULT_FILENAME}'...")
        with open(FINAL_RESULT_FILENAME, 'w') as f:
            json.dump(final_data, f, indent=2)
        
        print("\n✅ Process complete.")

    else:
        print("\nNo data to process.")