import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# Initialize client pointing to the global DashScope endpoint
client = OpenAI(
    api_key=os.environ.get("QWEN_API_KEY"),
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
)

try:
    print("Sending smoke-test payload to Qwen...")
    response = client.chat.completions.create(
        model="qwen-plus", # Using a standard available LLM tier for the test
        messages=[
            {"role": "user", "content": "System connection test. Respond with exactly the word: ACK"}
        ],
        max_tokens=10
    )
    print(f"\n[SUCCESS] Response received: {response.choices[0].message.content.strip()}")
except Exception as e:
    print(f"\n[FAILURE] Connection failed. Error trace:\n{e}")
