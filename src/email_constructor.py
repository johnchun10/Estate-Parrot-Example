from config import RESPONSE_TEMPLATE_PATH

def construct_response_body(recipient_name: str, questions: list[str], failed_fill: list[str], filled_pdfs: list[str]) -> str:
    template_html = open(RESPONSE_TEMPLATE_PATH, 'r').read()
    final_html = template_html.replace('{recipient_name}', recipient_name)

    questions_html = '<ul>'
    for question in questions:
        questions_html += f'<li>{question}</li>'
    questions_html += '</ul>'
    final_html = final_html.replace('{questions_list}', questions_html)

    return final_html

# Uses agent email body, adds greeting and signature
def construct_response_from_body(body: str, name: str) -> str:
    greeting = f"Hello {name},"
    signature = "Best regards,\n The Estate Parrot Team"
    return greeting + body + signature
