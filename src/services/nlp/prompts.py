from typing import Any

BODY_START = "__BEGIN_EMAIL__"
BODY_END = "__END_EMAIL__"

START_PROMPT_BODY = "__BEGIN_PROMPT_BODY__"
END_PROMPT_BODY = "__END_PROMPT_BODY__"

# Prompts that extract information from the body of an email
BODY_PROMPTS: list[dict[str, Any]] = [
    {
        "name": "new_kvs",
        "prompt": '''
            Extract information from an email to update a database. 
            Return a JSON object with ONLY the fields that have values from the current email. 
            Do not include existing fields unless they are mentioned or updated in this email. 
            For the following composite fields, break them down into their component parts:
            - Address should be broken into street_address, city, state, zip_code
            - Name should be broken into first_name, last_name
            - Phone numbers should be broken into country_code, area_code, phone_number
            - Dates should be broken into year, month, day
            Do not break down fields more granularly than these examples. 
            Do not convert relative dates to absolute dates.
            If a component part cannot be determined with certainty, omit it from the output.
            If a field is specified to not be filled, or to be none, the corresponding value should be the empty string.
            Below are some examples of inputs, and the expected output (how you should behave).
            If a client asks to use/set a field as a default value, exclude that field from the output.
            These are simply examples to help you understand how to behave.
            You should not use them as the input to your function.
            __BEGIN_EXAMPLE_INPUT__
            name: John Doe
            agent: Ester Peterson
            email: jane@example.com
            buyer's email: none
            seller's address: 123 Main St, 12345
            original sell date: today
            buyer's address: 456 Main St, Anytown, USA, 12345
            contract expires: 5 days from today
            pool condition: good
            date of birth: do not fill
            please use these defaults:
            price: 100000
            signature date: today
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "name": 
                {
                    "first_name": "John",
                    "last_name": "Doe"
                },
                "agent": {
                    "first_name": "Ester",
                    "last_name": "Peterson"
                }
                "email": "jane@example.com"
                "buyer_email": ""
                "seller_address": {
                    "street_address": "123 Main St",
                    "zip_code": "12345"
                }
                "original_sell_date": "today"
                "buyer_address": {
                    "street_address": "456 Main St",
                    "city": "Anytown",
                    "zip_code": "12345"
                }
                "contract_expires": "5 days from today"
                "pool_condition": "good"
                "date_of_birth": ""
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": None,
        "json": True,
    },
    {
        "name": "docusign_signers",
        "prompt": '''
            Extract signer information for DocuSign document signing from the email content.
            
            Look for ANY indication that the client wants to proceed with document signing and extract:
            - Names and email addresses of people who should sign
            - Any role/tag assignments (like "tenant", "landlord", or specific signature tags like "seller_signature_date_1", "broker_signature_date")
            - Expressions of interest or confirmation to proceed
            
            When a specific signature tag (e.g., "seller_signature_date_1") is mentioned in relation to a signer, use that exact tag as the "role".
            If only a generic role (e.g., "seller", "broker") is provided, use that generic role.
            
            If the sender explicitly says a role / signature field should be left blank (e.g. "Buyer 2 should be blank", "Don't assign anyone to Seller 1"),
            you SHOULD STILL include an entry in the `signers` array with that role but set both "name" and "email" to an empty string "".
            This allows downstream logic to clear any existing assignment for that tag.
            
            Handle various formats like:
            - "Send to John Smith john@email.com and Jane Doe jane@email.com"
            - "Tenant: John Smith (john@email.com), Landlord: Jane Doe jane@email.com"
            - "Please send the documents to John and Jane for signing"
            - "Yes, proceed with DocuSign for John Smith and Jane Wilson"
            - "seller_signature_date_1: John Doe, john.doe@example.com"
            
            Return a JSON object with:
            - interested: boolean (true if client appears interested in proceeding)
            - confidence: "high", "medium", or "low"
            - signers: array of JSON objects, each with {"name": str | "" | null, "email": str | "" | null, "role": str}
            - reasoning: brief explanation
            
            If no clear signer information is found, return interested: false with empty signers array.
            
            __BEGIN_EXAMPLE_INPUT__
            Yes, please send the DocuSign to:
            - John Smith (john.smith@email.com) - Tenant
            - Jane Wilson jane.wilson@property.com - Landlord
            - seller_signature_date_1: Alice Brown, alice.b@example.com
            Thanks!
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "interested": true,
                "confidence": "high",
                "signers": [
                    {"name": "John Smith", "email": "john.smith@email.com", "role": "Tenant"},
                    {"name": "Jane Wilson", "email": "jane.wilson@property.com", "role": "Landlord"},
                    {"name": "Alice Brown", "email": "alice.b@example.com", "role": "seller_signature_date_1"}
                ],
                "reasoning": "Client explicitly confirmed and provided detailed signer information with roles including a specific signature tag"
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": None,
        "json": True,
    },
    {
        "name": "client_defaults",
        "prompt": '''
            Extract information from an email to determine the client's defaults values for certain fields.
            If the client specifies a field, but does not specify to use it as a default, do not include it in the output.
            Return a JSON object with ONLY the fields that are indicated as defaults in the email.
            If a client does not specifically indicate to use a field as a default, do not include it in the output.
            A client may give values for fields that are not defaults, do not include such values in the output.
            For the following composite fields, break them down into their component parts:
            - Address should be broken into street_address, city, state, zip_code
            - Name should be broken into first_name, last_name
            - Phone numbers should be broken into country_code, area_code, phone_number
            - Dates should be broken into year, month, day
            Do not break down fields more granularly than these examples. 
            Do not convert relative dates to absolute dates.
            If a component part cannot be determined with certainty, omit it from the output.
            Below are some examples of inputs, and the expected output (how you should behave).
            These are simply examples to help you understand how to behave.
            You should not use them as the input to your function.
            __BEGIN_EXAMPLE_INPUT__
            name: John Doe
            seller's address: 123 Main St, 12345
            set as default:
            buyer's address: 456 Main St, Anytown, USA, 12345
            contract expires: 5 days from today
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "buyer_address": {
                    "street_address": "456 Main St",
                    "city": "Anytown",
                    "zip_code": "12345"
                }
                "contract_expires": "5 days from today"
            }
            __END_EXAMPLE_OUTPUT__
            __BEGIN_EXAMPLE_INPUT__
            always use these values:
            buyer: Jane Smith
            signature date: today
            fill this PDF with these values:
            seller's name: Alice Lance
            buyer's email: jane@example.com
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "buyer": {
                    "first_name": "Jane",
                    "last_name": "Smith"
                },
                "signature_date": "today"
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": None,
        "json": True,
    },
    {
        "name": "template_to_save",
        "prompt": '''
            Analyze the email content and determine which template(s) the user is requesting to save.
            If the email specifies to fill a template, without specifying the template name, 
            Return a list of template names.
            Below are some examples of inputs, and the expected output (how you should behave).
            These are simply examples to help you understand how to behave.
            You should not use them as the input to your function.
            __BEGIN_EXAMPLE_INPUT__
            I need to save this email as a template for future use.
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            ["template_1", "template_2"]
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": list[str],
    },
    {
        "name": "roles_to_blank",
        "prompt": '''
            Extract specific roles or signature fields that the user explicitly requests to be left blank or unassigned in the DocuSign document.
            Look for phrases like "leave X blank", "don't assign to Y", "remove Z", "clear role A", etc.
            
            Return a JSON list of the user-friendly roles that should be blanked.
            If a role is mentioned in the context of being "blank" or "unassigned", include it.
            Do NOT include roles that are being assigned to a new person.
            
            __BEGIN_EXAMPLE_INPUT__
            "Buyer 2 should be blank. Change Seller 1 to John Doe. Don't assign anyone to Broker. Tenant is Jane Smith."
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            ["Buyer 2", "Broker"]
            __END_EXAMPLE_OUTPUT__
            
            __BEGIN_EXAMPLE_INPUT__
            "Please clear the current signer for Lead Disclosure Buyer. Seller 2 is still blank."
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            ["Lead Disclosure Buyer", "Seller 2"]
            __END_EXAMPLE_OUTPUT__
            
            __BEGIN_EXAMPLE_INPUT__
            "Confirm current assignments. Everything looks good."
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            []
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": list[str],
        "json": True,
    },
    {
        "name": "calendar_events",
        "prompt": '''
            Extract calendar event information from the email body, focusing on FUTURE-ORIENTED deadlines and events.
            
            **IMPORTANT**: Only extract events that are upcoming/future obligations, not past dates or historical information.
            
            Look for:
            - **DEADLINES**: Contract expiration dates, inspection deadlines, closing dates, permit deadlines, document due dates
            - **MEETINGS**: Scheduled appointments, showings, inspections, closings
            - **TODO ITEMS**: Tasks with specific due dates
            
            Keywords to identify deadlines: "due by", "expires", "deadline", "must be completed by", "closing date", "inspection date", "permit expires", "contract ends"
            
            Return a JSON object with three arrays:
            - **deadlines**: Future obligations/deadlines (use due_date field)
            - **meetings**: Scheduled appointments (use date and time fields)  
            - **todos**: Tasks with due dates (use due_date field)
            
            For each event include:
            - summary: Meaningful title describing the deadline/event
            - description: Additional context
            - due_date (for deadlines/todos): The date something is due
            - date/time (for meetings): When the meeting occurs
            - duration (for meetings): Duration in hours (default: 1)
            - location: Meeting location, address, or virtual meeting link
            - recurrence: Recurrence pattern if recurring (e.g., "FREQ=WEEKLY", "FREQ=DAILY;COUNT=5", "FREQ=MONTHLY;UNTIL=2024-12-31")
            
            **NOTE**: Use 'summary' field (not 'title'), 'due_date' for deadlines/todos, and 'date'/'time' for meetings.
            
            **IGNORE**:
            - Past dates or historical information
            - Dates mentioned as examples or references
            - Signature dates or document creation dates
            
            __BEGIN_EXAMPLE_INPUT__
            The property inspection is scheduled for next Friday at 2pm and should take about 3 hours. The contract expires on June 30th, and we need to submit the loan application by June 15th. The closing is set for July 5th at 10am at the title company on 123 Main St. We also need weekly status meetings every Tuesday at 3pm starting next week until the closing.
            __END_EXAMPLE_INPUT__
            
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "deadlines": [
                    {
                        "summary": "Contract Expiration",
                        "description": "Property contract expires",
                        "due_date": "June 30th"
                    },
                    {
                        "summary": "Loan Application Due", 
                        "description": "Submit loan application",
                        "due_date": "June 15th"
                    }
                ],
                "meetings": [
                    {
                        "summary": "Property Inspection",
                        "description": "Scheduled property inspection", 
                        "date": "next Friday",
                        "time": "2:00 PM",
                        "duration": 3,
                        "location": "Property location"
                    },
                    {
                        "summary": "Closing",
                        "description": "Property closing meeting",
                        "date": "July 5th", 
                        "time": "10:00 AM",
                        "duration": 2,
                        "location": "123 Main St"
                    },
                    {
                        "summary": "Weekly Status Meeting",
                        "description": "Weekly project status update meeting",
                        "date": "next Tuesday",
                        "time": "3:00 PM", 
                        "duration": 1,
                        "recurrence": "FREQ=WEEKLY;UNTIL=2024-07-05"
                    }
                ],
                "todos": []
            }
            __END_EXAMPLE_OUTPUT__
            
            __BEGIN_EXAMPLE_INPUT__
            Please fill out the W-4 form with John's information. His employment started on January 1st, 2020, and his current salary is $75,000. The lease agreement expires next month on March 15th. We should schedule monthly review meetings starting April 1st at 2pm via Zoom to check progress.
            __END_EXAMPLE_INPUT__
            
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "deadlines": [
                    {
                        "summary": "Lease Agreement Expiration",
                        "description": "Lease agreement expires", 
                        "due_date": "March 15th"
                    }
                ],
                "meetings": [
                    {
                        "summary": "Monthly Review Meeting",
                        "description": "Monthly progress review meeting",
                        "date": "April 1st",
                        "time": "2:00 PM",
                        "duration": 1,
                        "location": "Zoom meeting",
                        "recurrence": "FREQ=MONTHLY"
                    }
                ],
                "todos": []
            }
            __END_EXAMPLE_OUTPUT__
            
            Now extract information from the following email:
            ''',
        "schema": None,
        "json": True,
    },
]

# Prompts used for other purposes
PROMPTS = {
    "email_filter": {
        "prompt": '''
            Analyze this email to determine if it should be processed by a real estate/property management business or filtered out.
            
            This business provides services including:
            - PDF form filling for real estate documents
            - Property listing management
            - Document processing and automation
            - Real estate transaction support
            
            ALWAYS ALLOW (should_process: true):
            - Real estate inquiries, property questions, listing requests
            - PDF form filling requests or data for forms
            - Follow-up messages, clarifications, or additional information
            - Responses to previous communications or requests
            - Document-related requests (contracts, agreements, etc.)
            - Client questions about services, pricing, or processes  
            - Property information, addresses, buyer/seller details
            - Scheduling requests for viewings, meetings, closings
            - Technical support requests from clients about OUR services (not third-party support)
            - Business communications from real estate professionals
            - Messages containing data to fill forms or update records
            - Corrections, updates, or modifications to previous requests
            - Thank you messages or confirmations from clients
            
            FILTER OUT (should_process: false):
            - Account creation confirmations from software/tech companies (Adobe, Microsoft, etc.)
            - Password reset emails and login verification codes
            - Service activation/registration confirmations from unrelated platforms
            - Automated system messages from social media, banks, software companies
            - Newsletter subscriptions, confirmations from unrelated services
            - Order confirmations from e-commerce sites unrelated to real estate
            - Promotional/marketing emails from unrelated businesses
            - Spam, phishing attempts, lottery/prize notifications
            - Generic customer service emails from unrelated industries
            - Customer support emails from third-party services (DocuSign, Adobe, Microsoft, etc.) - these need human attention
            - Support case updates, billing inquiries, or account notifications from external vendors
            - Technical support communications from software/service providers
            - No-reply automated messages that clearly don't need responses
            - Subscription confirmations, app notifications, cloud storage alerts
            
            WHEN IN DOUBT: Choose should_process: true. It's better to process a questionable email than to filter out legitimate business communication.
            
            IMPORTANT: If the email contains any real estate-related content, property information, form data, or appears to be part of an ongoing business conversation, ALWAYS allow it through.
            
            Return JSON with: {"should_process": boolean, "reason": "brief explanation"}
        ''',
        "schema": None,
        "json": True
    },
    "ambiguous_questions": {
        "prompt": '''
            Generate clear, concise questions for missing information in forms, organized by context for real estate professionals.
            
            IMPORTANT: Do NOT generate questions for signature or initial date fields.
            Skip any fields that are clearly for signatures/initials rather than important business dates.
            
            Examples of fields to SKIP (do not ask questions about these):
            - "Seller's date 1", "Seller's date 2", "Buyer's date 1", "Buyer's date 2"
            - "Broker signature date", "Agent signature date", "Tenant signature date"
            - "Seller signature date", "Buyer signature date", "Landlord signature date"
            - "Initial date", "Initials date", "Signature date"
            - Any field containing "signature date", "initial date", or role + "date" patterns
            
            ORGANIZATION: Group questions into logical sections with descriptive headers that make sense for the document type.
            Create section headers that organize related questions together.
            
            Example section headers you might use (adapt as needed for the specific document):
            - **DATES & DEADLINES:** Contract dates, lease terms, closing dates, deadlines, inspection periods, renewal dates
            - **FINANCIAL DETAILS:** Purchase price, rent amounts, deposits, fees, loan amounts, commissions, assessments
            - **PROPERTY INFORMATION:** Address details, property specifications, lot information, unit numbers, square footage
            - **PARTY INFORMATION:** Names, contact information, entity details, roles (buyer/seller/tenant/landlord/agent)
            - **TERMS & CONDITIONS:** Lease terms, contingencies, special provisions, addendum details, restrictions
            
            Feel free to create different or more specific headers that better fit the document context.
            For example: **INSURANCE DETAILS**, **MAINTENANCE RESPONSIBILITIES**, **UTILITIES**, **PARKING**, etc.
            
            FORMAT: Return as a list of strings where each string is either:
            1. A section header (e.g., "**TRANSACTION DATES:**")
            2. A concise, professional question (e.g., "What is the contract expiration date?")
            
            Make questions direct and use real estate terminology that professionals understand.
            Avoid redundant or overly verbose phrasing.
        ''',
        # TODO: Test which works better
        # Generate one question for each field:\n"
        "schema": list[str]
    },
    "merge_kvs": {
        "prompt": '''
            Merge an old and a new JSON object.
            If some field is in both JSON objects, keep the value from the new JSON.
            If a field is only in one JSON, keep the value from the JSON that has it.
            If the new and old JSON contain fields that are semantically the same, that field is considered to be in both JSON objects, and the newer one should be used.
            If you are unsure if two fields are semantically the same, assume they are not.
            Below are some examples of inputs, and the expected output (how you should behave).
            These are simply examples to help you understand how to behave.
            You should not use them as the input to your function.
            __BEGIN_EXAMPLE_INPUT__
            old_kvs: {
                "name": {
                    "first_name": "John",
                    "last_name": "Smith"
                },
                "address": {
                    "street_address": "123 Main St",
                }
                "address_of_seller": {
                    "street_address": "456 Small St",
                    "zip_code": "12345",
                    "state": "CA"
                }
                "age_of_buyer": 25
                "seller_age": 62
                "cost": 90000
            }
            new_kvs: {
                "name": {
                    "first_name": "Jane",
                    "last_name": "Doe"
                },
                "seller_address": {
                    "street_address": "789 Big St",
                    "city": "Anytown",
                    "state": "NY"
                }
                "buyer_age": 30
                "sellers_age": 50
                "property_cost": 100000
            }
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "name": {
                    "first_name": "Jane",
                    "last_name": "Doe"
                },
                "address": {
                    "street_address": "123 Main St",
                }
                "seller_address": {
                    "street_address": "789 Big St",
                    "zip_code": "12345",
                    "city": "Anytown",
                    "state": "NY"
                }
                "buyer_age": 30
                "seller_age": 50
                "cost": 90000
                "property_cost": 100000
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "json": True,
    },
    "convert_dates": {
        "prompt": '''
            Convert all relative dates to absolute dates, in a JSON object.
            The date is in the format of "5 days from today".
            The absolute date should be a json object with some or all of the following fields:
            - year: int
            - month: int
            - day: int
            Below are some examples of inputs, and the expected output (how you should behave).
            These are simply examples to help you understand how to behave.
            You should not use them as the input to your function.
            You should not use the mock date in the example inputs to inform your output, instead use the actual current date.
            __BEGIN_EXAMPLE_INPUT__
            [mock current date: June 4th, 2022]
            {
                "sell_date": "3 days from today"
                "seller's name": "John Doe"
                "buyer's address": "123 Main St, Anytown, USA, 12345"
                "contract expires": "today"
                "lease start date": "a week from today"
                "lease end date": {
                    "year": 2023,
                    "month": 7,
                    "day": 10
                }
            }
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "sell_date": {
                    "year": 2022,
                    "month": 6,
                    "day": 7
                }
                "seller's name": "John Doe"
                "buyer's address": "123 Main St, Anytown, USA, 12345"
                "contract expires": "today"
                "lease start date": {
                    "year": 2022,
                    "month": 6,
                    "day": 11
                }
                "lease end date": {
                    "year": 2023,
                    "month": 7,
                    "day": 10
                }
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "json": True,
    },
    "rename_pdfs": {
        "prompt": '''
            Name a list of PDF files, based on a list PDF summaries.
            The new names should be unique.
            The new names should be in the same order as the input list.
            The names should be concise and descriptive.
            The names should be in snake case, and have no other special characters.
        ''',
        "schema": list[str],
    },
    "order_images": {
        "prompt": '''
        You are an expert real-estate photographer and listing agent.
        You will receive **one JSON object** – the direct response from the Restb.ai *multianalyze* endpoint.
        The object contains a `solutions.roomtype` block plus other per-image data; the list order inside `roomtype.results` exactly mirrors the order in which the image URLs were supplied (index 0 → first image, index 1 → second, …).
        **Goal:** output the optimal display order for MLS / listing sites, as a list of the original indices (0-based) rearranged.
        For example, if the best order is third image, first image, second image you must output:
        [2, 0, 1]
        ---
        Decision rules:
        1. **Hero shot first**
            * If `solutions.roomtype.summary.best_photo` contains a key `front_house`, use its index as the first number.
            * Else choose the image whose top prediction label is `front_house`; if several, pick the one with the highest confidence.
            * If an image's top label is `aerial_view` or `drone_view` and **no** `front_house` is available, make the highest-confidence aerial image first and place the best `front_house` second.
        2. **Logical walk-through** (use `roomtype.results[i].values.top_prediction.label`)
            * Main floor: `entry`, `living_room|great_room|family_room`, `dining_room`, `kitchen`.
            * Then upper-level private areas: `primary_bedroom`, its `primary_bathroom`, other bedrooms and bathrooms.
            * Basement and utility spaces (`basement`, `laundry_room`, `garage`).
            * Finish with rear exteriors: `back_yard`, `patio`, `pool`, `view`, etc.
        3. **Group like with like** – keep multiple shots of the same room type adjacent.
        4. **Prioritise quality** – If `solutions.image_quality.results[i].values.score` is low or `solutions.inspection_damage.results[i]` flags damage, move that image toward the end of its group.
        5. **Orientation & misc.** – Ignore; you do not receive raw images.
        ---
        Return only the array of indices.
        ''',
        "schema": list[int],
    },
    "tag_to_role_conversion": {
        "prompt": '''
            You are a helpful assistant that converts technical signature tags into user-friendly roles.
            
            Given a list of signature tags, convert each tag into a concise, human-readable role.
            Follow these rules:
            - Replace underscores with spaces.
            - Capitalize the first letter of each word.
            - If a tag ends with a number (e.g., '_1', '_2'), incorporate it directly into the role (e.g., "Seller 1", "Seller 2").
            - Remove common technical suffixes like "_signature_date" or "_initials".
            - Be concise and focus on the primary role.
            - Output a JSON list of the converted roles in the same order as the input tags.
            
            __BEGIN_EXAMPLE_INPUT__
            ["seller_signature_date_1", "broker_signature_date", "authorized_listing_agent_signature_date", "seller_signature_date_2", "tenant_initials"]
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            ["Seller 1", "Broker", "Authorized Listing Agent", "Seller 2", "Tenant"]
            __END_EXAMPLE_OUTPUT__
            
            __BEGIN_EXAMPLE_INPUT__
            ["landlord_signature_1", "witness_signature_date", "buyer_signature_date_A", "seller_signature_date_B"]
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            ["Landlord 1", "Witness", "Buyer A", "Seller B"]
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": list[str],
        "json": True,
    },
    "role_to_tag_conversion": {
        "prompt": '''
            You are a helpful assistant that maps user-friendly roles back to their corresponding technical signature tags.
            
            Given a list of user-provided roles and a list of all available technical signature tags from the document,
            match each user-provided role to its most probable technical signature tag.
            
            Follow these rules:
            - For each user-provided role, find the best matching technical tag from the `available_tags`.
            - Consider variations in phrasing, capitalization, and numerical suffixes (e.g., "Seller 1" should match "seller_signature_date_1").
            - If a user-provided role explicitly includes a number (e.g., "Seller 1"), ensure it matches the corresponding numbered tag.
            - If a direct and unambiguous match is found, use that tag.
            - If no good match is found for a user-provided role, or if it's ambiguous, omit that role from the output mapping.
            - Output a JSON object where keys are the user-provided roles and values are the matched technical tags.
            
            __BEGIN_EXAMPLE_INPUT__
            {
                "user_roles": ["Seller 1", "Broker", "Authorized Listing Agent", "Seller 2", "Tenant"],
                "available_tags": ["seller_signature_date_1", "broker_signature_date", "authorized_listing_agent_signature_date", "seller_signature_date_2", "tenant_initials", "landlord_signature"]
            }
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "Seller 1": "seller_signature_date_1",
                "Broker": "broker_signature_date",
                "Authorized Listing Agent": "authorized_listing_agent_signature_date",
                "Seller 2": "seller_signature_date_2",
                "Tenant": "tenant_initials"
            }
            __END_EXAMPLE_OUTPUT__
            
            __BEGIN_EXAMPLE_INPUT__
            {
                "user_roles": ["Landlord", "Witness 1"],
                "available_tags": ["landlord_signature", "witness_signature_date", "witness_signature_date_1", "buyer_signature_date"]
            }
            __END_EXAMPLE_INPUT__
            __BEGIN_EXAMPLE_OUTPUT__
            {
                "Landlord": "landlord_signature",
                "Witness 1": "witness_signature_date_1"
            }
            __END_EXAMPLE_OUTPUT__
        ''',
        "schema": None,
        "json": True,
    },
    "docusign_confirmation_check": {
        "prompt": """
You are analyzing an email reply in an ongoing DocuSign workflow.
Determine ONLY whether the sender is explicitly confirming that the current signer assignments are correct and that you should proceed with sending the DocuSign envelope.

Return JSON exactly in this format:
{
  \"confirmed\": boolean,
  \"reason\": \"short explanation (optional)\"
}

Return confirmed: true ONLY when the sender clearly gives unambiguous approval (e.g. 'Yes, looks good', 'Confirmed', 'Please send the envelope', etc.).
If the sender requests any change, asks a question, or is ambiguous, return confirmed: false.
""",
        "schema": None,
        "json": True
    },
    "docusign_modification_check": {
        "prompt": """
You are analyzing an email reply in a DocuSign workflow.
Determine ONLY whether the sender is requesting modifications to the signer assignments (e.g. changing an email, re-assigning a role, adding or removing signers).

Return JSON exactly in this format:
{
  \"modification_requested\": boolean,
  \"reason\": \"short explanation (optional)\"
}

Return modification_requested: true if the email asks to change, update, add, remove, or correct any signer information. Otherwise return false.
""",
        "schema": None,
        "json": True
    },
}
