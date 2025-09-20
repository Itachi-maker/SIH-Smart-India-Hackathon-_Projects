from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import jwt
import json
import os
from datetime import datetime, timedelta
from functools import wraps
import requests
from dotenv import load_dotenv

try:
    load_dotenv()
except:
    # If .env file has encoding issues or doesn't exist, use default values
    pass

app = Flask(__name__)
CORS(app)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')

# Load JSON databases
def load_json(filename):
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return []

def save_json(filename, data):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# Load databases
colleges = load_json('colleges.json')
courses = load_json('courses.json')
quiz_questions = load_json('quiz_questions.json')

# User database (in-memory for simplicity)
users = load_json('users.json') if os.path.exists('users.json') else []
quiz_results = load_json('quiz_results.json') if os.path.exists('quiz_results.json') else []
timelines = load_json('timelines.json') if os.path.exists('timelines.json') else []

# JWT token decorator
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'message': 'Token is missing!'}), 401
        
        try:
            if token.startswith('Bearer '):
                token = token[7:]
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=['HS256'])
            current_user = next((user for user in users if user['id'] == data['user_id']), None)
            if not current_user:
                return jsonify({'message': 'User not found!'}), 401
        except:
            return jsonify({'message': 'Token is invalid!'}), 401
        
        return f(current_user, *args, **kwargs)
    return decorated

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login')
def login_page():
    return render_template('login.html')

@app.route('/signup')
def signup_page():
    return render_template('signup.html')

@app.route('/quiz')
def quiz_page():
    return render_template('quiz.html')

@app.route('/colleges')
def colleges_page():
    return render_template('colleges.html')

@app.route('/timeline')
def timeline_page():
    return render_template('timeline.html')

@app.route('/profile')
def profile_page():
    return render_template('profile.html')

# API Routes
@app.route('/api/register', methods=['POST'])
def register():
    data = request.get_json()
    
    # Check if user already exists
    if any(user['email'] == data['email'] for user in users):
        return jsonify({'message': 'User already exists!'}), 400
    
    # Create new user
    new_user = {
        'id': len(users) + 1,
        'name': data['name'],
        'email': data['email'],
        'password': data['password'],  # In production, hash this
        'education_background': data.get('education_background', ''),
        'course_plan': data.get('course_plan', ''),
        'created_at': datetime.now().isoformat()
    }
    
    users.append(new_user)
    save_json('users.json', users)
    
    # Generate token
    token = jwt.encode({
        'user_id': new_user['id'],
        'exp': datetime.utcnow() + timedelta(hours=24)
    }, app.config['SECRET_KEY'], algorithm='HS256')
    
    return jsonify({
        'message': 'User created successfully!',
        'token': token,
        'user': {
            'id': new_user['id'],
            'name': new_user['name'],
            'email': new_user['email']
        }
    })

@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    
    user = next((user for user in users if user['email'] == data['email'] and user['password'] == data['password']), None)
    
    if not user:
        return jsonify({'message': 'Invalid credentials!'}), 401
    
    token = jwt.encode({
        'user_id': user['id'],
        'exp': datetime.utcnow() + timedelta(hours=24)
    }, app.config['SECRET_KEY'], algorithm='HS256')
    
    return jsonify({
        'message': 'Login successful!',
        'token': token,
        'user': {
            'id': user['id'],
            'name': user['name'],
            'email': user['email']
        }
    })

@app.route('/api/quiz/questions', methods=['GET'])
def get_quiz_questions():
    return jsonify(quiz_questions)

@app.route('/api/quiz/submit', methods=['POST'])
@token_required
def submit_quiz(current_user):
    data = request.get_json()
    answers = data['answers']
    
    # Calculate score
    score = 0
    for i, answer in enumerate(answers):
        if i < len(quiz_questions) and answer == quiz_questions[i]['correct_answer']:
            score += 1
    
    percentage = (score / len(quiz_questions)) * 100
    
    # Save quiz result
    quiz_result = {
        'id': len(quiz_results) + 1,
        'user_id': current_user['id'],
        'score': score,
        'percentage': percentage,
        'answers': answers,
        'timestamp': datetime.now().isoformat()
    }
    
    quiz_results.append(quiz_result)
    save_json('quiz_results.json', quiz_results)
    
    # Generate AI recommendations
    recommendations = generate_ai_recommendations(answers, percentage)
    
    return jsonify({
        'score': score,
        'percentage': percentage,
        'total_questions': len(quiz_questions),
        'recommendations': recommendations
    })

def generate_ai_recommendations(answers, percentage):
    """Generate AI-powered course recommendations using Gemini API"""
    try:
        api_key = os.getenv('GEMINI_API_KEY')
        if not api_key:
            return generate_rule_based_recommendations(answers, percentage)
        
        # Prepare context for AI
        context = f"""
        Based on a career guidance quiz with the following answers and {percentage}% score:
        {json.dumps(answers, indent=2)}
        
        Please provide 3-5 specific course recommendations with detailed descriptions.
        Focus on courses that match the user's interests and abilities.
        """
        
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
        
        payload = {
            "contents": [{
                "parts": [{"text": context}]
            }]
        }
        
        response = requests.post(url, json=payload, timeout=10)
        
        if response.status_code == 200:
            result = response.json()
            if 'candidates' in result and len(result['candidates']) > 0:
                content = result['candidates'][0]['content']['parts'][0]['text']
                return [{"course": line.strip(), "description": "AI-generated recommendation"} 
                       for line in content.split('\n') if line.strip() and not line.startswith('#')]
    except Exception as e:
        print(f"AI API error: {e}")
    
    return generate_rule_based_recommendations(answers, percentage)

def generate_rule_based_recommendations(answers, percentage):
    """Fallback rule-based recommendations"""
    recommendations = []
    
    # Analyze answers and provide recommendations
    if percentage >= 80:
        recommendations.extend([
            {"course": "Computer Science Engineering", "description": "Excellent analytical skills suggest strong potential in programming and software development."},
            {"course": "Data Science", "description": "High score indicates aptitude for data analysis and machine learning."}
        ])
    elif percentage >= 60:
        recommendations.extend([
            {"course": "Business Administration", "description": "Good problem-solving skills suitable for management roles."},
            {"course": "Engineering", "description": "Strong technical aptitude for various engineering disciplines."}
        ])
    else:
        recommendations.extend([
            {"course": "Liberal Arts", "description": "Broad interests suggest potential in humanities and social sciences."},
            {"course": "General Studies", "description": "Exploratory approach suitable for discovering specific interests."}
        ])
    
    return recommendations

@app.route('/api/colleges', methods=['GET'])
def get_colleges():
    state = request.args.get('state')
    course = request.args.get('course')
    college_type = request.args.get('type')
    
    filtered_colleges = colleges
    
    if state:
        filtered_colleges = [c for c in filtered_colleges if state.lower() in c.get('state', '').lower()]
    if course:
        filtered_colleges = [c for c in filtered_colleges if course.lower() in c.get('courses', '').lower()]
    if college_type:
        filtered_colleges = [c for c in filtered_colleges if college_type.lower() in c.get('type', '').lower()]
    
    return jsonify(filtered_colleges)

@app.route('/api/timeline', methods=['GET'])
@token_required
def get_timeline(current_user):
    user_timeline = [t for t in timelines if t['user_id'] == current_user['id']]
    return jsonify(user_timeline)

@app.route('/api/timeline', methods=['POST'])
@token_required
def add_timeline_item(current_user):
    data = request.get_json()
    
    timeline_item = {
        'id': len(timelines) + 1,
        'user_id': current_user['id'],
        'title': data['title'],
        'description': data['description'],
        'date': data['date'],
        'type': data['type'],
        'created_at': datetime.now().isoformat()
    }
    
    timelines.append(timeline_item)
    save_json('timelines.json', timelines)
    
    return jsonify({'message': 'Timeline item added successfully!', 'item': timeline_item})

@app.route('/api/timeline/<int:item_id>', methods=['PUT'])
@token_required
def update_timeline_item(current_user, item_id):
    data = request.get_json()
    
    timeline_item = next((t for t in timelines if t['id'] == item_id and t['user_id'] == current_user['id']), None)
    
    if not timeline_item:
        return jsonify({'message': 'Timeline item not found!'}), 404
    
    timeline_item.update({
        'title': data['title'],
        'description': data['description'],
        'date': data['date'],
        'type': data['type'],
        'updated_at': datetime.now().isoformat()
    })
    
    save_json('timelines.json', timelines)
    
    return jsonify({'message': 'Timeline item updated successfully!', 'item': timeline_item})

@app.route('/api/timeline/<int:item_id>', methods=['DELETE'])
@token_required
def delete_timeline_item(current_user, item_id):
    global timelines
    
    timeline_item = next((t for t in timelines if t['id'] == item_id and t['user_id'] == current_user['id']), None)
    
    if not timeline_item:
        return jsonify({'message': 'Timeline item not found!'}), 404
    
    timelines = [t for t in timelines if t['id'] != item_id]
    save_json('timelines.json', timelines)
    
    return jsonify({'message': 'Timeline item deleted successfully!'})

@app.route('/api/profile', methods=['GET'])
@token_required
def get_profile(current_user):
    user_quiz_results = [r for r in quiz_results if r['user_id'] == current_user['id']]
    return jsonify({
        'user': current_user,
        'quiz_results': user_quiz_results
    })

@app.route('/api/profile', methods=['PUT'])
@token_required
def update_profile(current_user):
    data = request.get_json()
    
    current_user.update({
        'name': data.get('name', current_user['name']),
        'education_background': data.get('education_background', current_user['education_background']),
        'course_plan': data.get('course_plan', current_user['course_plan'])
    })
    
    save_json('users.json', users)
    
    return jsonify({'message': 'Profile updated successfully!', 'user': current_user})

if __name__ == '__main__':
    app.run(debug=True, port=int(os.getenv('PORT', 5000)))
