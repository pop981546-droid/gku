import os
import asyncio
import sqlite3
import threading
import time
import subprocess
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
import logging

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Bot Configuration
BOT_TOKEN = "8295354275:AAFcUhyeLu8Un0z8J6rbtRRVgOMrJXYLDfQ"
ADMIN_IDS = [7594659577]
OWNER_NAME = "@root_h4x"
CHANNEL_ID = "-1003200081005"

# Database setup
def init_db():
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            join_date TEXT,
            free_hostings_left INTEGER DEFAULT 2,
            is_premium INTEGER DEFAULT 0,
            premium_expiry TEXT,
            max_hostings INTEGER DEFAULT 2,
            is_blocked INTEGER DEFAULT 0
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS hostings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            file_name TEXT,
            file_id TEXT,
            start_time TEXT,
            status TEXT DEFAULT 'running',
            process_id TEXT,
            data_used INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS premium_keys (
            key TEXT PRIMARY KEY,
            max_hostings INTEGER,
            duration_seconds INTEGER,
            used_by INTEGER DEFAULT NULL,
            used_date TEXT DEFAULT NULL
        )
    ''')
    
    conn.commit()
    conn.close()

init_db()

class HostingManager:
    def __init__(self):
        self.active_processes = {}
    
    def start_hosting(self, file_path, user_id, file_name):
        try:
            # Create a unique process ID
            process_id = f"{user_id}_{int(time.time())}"
            
            # Start the Python file with proper environment
            process = subprocess.Popen(
                ['python', '-u', file_path],  # -u for unbuffered output
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            # Store process info
            self.active_processes[process_id] = {
                'process': process,
                'user_id': user_id,
                'file_name': file_name,
                'start_time': datetime.now(),
                'data_sent': 0,
                'data_received': 0,
                'status': 'running',
                'file_path': file_path
            }
            
            # Start monitoring thread
            thread = threading.Thread(target=self._monitor_process, args=(process_id,))
            thread.daemon = True
            thread.start()
            
            logger.info(f"Started hosting process {process_id} for file {file_name}")
            return process_id
        except Exception as e:
            logger.error(f"Error starting hosting: {e}")
            return None
    
    def _monitor_process(self, process_id):
        process_info = self.active_processes.get(process_id)
        if not process_info:
            return
        
        process = process_info['process']
        
        try:
            while True:
                # Check if process is still running
                return_code = process.poll()
                if return_code is not None:
                    process_info['status'] = 'stopped'
                    logger.info(f"Process {process_id} stopped with return code {return_code}")
                    self._update_hosting_stats(process_id)
                    break
                
                # Read stdout
                try:
                    stdout_line = process.stdout.readline()
                    if stdout_line:
                        process_info['data_sent'] += len(stdout_line)
                        logger.info(f"Process {process_id} output: {stdout_line.strip()}")
                except:
                    pass
                
                # Read stderr  
                try:
                    stderr_line = process.stderr.readline()
                    if stderr_line:
                        process_info['data_received'] += len(stderr_line)
                        logger.error(f"Process {process_id} error: {stderr_line.strip()}")
                except:
                    pass
                
                # Update database every 10 seconds
                self._update_hosting_stats(process_id)
                time.sleep(10)
                
        except Exception as e:
            logger.error(f"Error monitoring process {process_id}: {e}")
            process_info['status'] = 'error'
            self._update_hosting_stats(process_id)
    
    def _update_hosting_stats(self, process_id):
        process_info = self.active_processes.get(process_id)
        if process_info:
            conn = sqlite3.connect('bot_data.db')
            cursor = conn.cursor()
            
            total_data = process_info['data_sent'] + process_info['data_received']
            status = process_info.get('status', 'running')
            
            cursor.execute('''
                UPDATE hostings 
                SET data_used = ?, status = ?
                WHERE process_id = ?
            ''', (total_data, status, process_id))
            
            conn.commit()
            conn.close()
    
    def stop_hosting(self, process_id):
        process_info = self.active_processes.get(process_id)
        if process_info:
            try:
                process = process_info['process']
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                process_info['status'] = 'stopped'
                self._update_hosting_stats(process_id)
                
                # Clean up file
                try:
                    if os.path.exists(process_info['file_path']):
                        os.remove(process_info['file_path'])
                except:
                    pass
                    
                return True
            except Exception as e:
                logger.error(f"Error stopping process {process_id}: {e}")
        return False
    
    def get_hosting_stats(self, process_id):
        process_info = self.active_processes.get(process_id)
        if process_info:
            return {
                'running': process_info['process'].poll() is None,
                'start_time': process_info['start_time'],
                'data_used': process_info['data_sent'] + process_info['data_received'],
                'file_name': process_info['file_name'],
                'status': process_info.get('status', 'running')
            }
        return None

hosting_manager = HostingManager()

# Database helper functions
def get_user(user_id):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    
    if user:
        return {
            'user_id': user[0],
            'username': user[1],
            'join_date': user[2],
            'free_hostings_left': user[3],
            'is_premium': user[4],
            'premium_expiry': user[5],
            'max_hostings': user[6],
            'is_blocked': user[7]
        }
    return None

def create_user(user_id, username):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, username, join_date, free_hostings_left)
        VALUES (?, ?, ?, 2)
    ''', (user_id, username, datetime.now().isoformat()))
    conn.commit()
    conn.close()

def update_user_premium(user_id, max_hostings, duration_seconds):
    expiry_date = datetime.now() + timedelta(seconds=duration_seconds)
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE users 
        SET is_premium = 1, premium_expiry = ?, max_hostings = ?
        WHERE user_id = ?
    ''', (expiry_date.isoformat(), max_hostings, user_id))
    conn.commit()
    conn.close()

def get_user_active_hostings(user_id):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT COUNT(*) FROM hostings 
        WHERE user_id = ? AND status = 'running'
    ''', (user_id,))
    count = cursor.fetchone()[0]
    conn.close()
    return count

def add_hosting_record(user_id, file_name, file_id, process_id):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO hostings (user_id, file_name, file_id, start_time, process_id)
        VALUES (?, ?, ?, ?, ?)
    ''', (user_id, file_name, file_id, datetime.now().isoformat(), process_id))
    conn.commit()
    conn.close()

def get_all_hostings():
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT h.*, u.username 
        FROM hostings h 
        LEFT JOIN users u ON h.user_id = u.user_id
        ORDER BY h.start_time DESC
    ''')
    hostings = cursor.fetchall()
    conn.close()
    return hostings

def create_premium_key(key, max_hostings, duration_seconds):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO premium_keys (key, max_hostings, duration_seconds)
        VALUES (?, ?, ?)
    ''', (key, max_hostings, duration_seconds))
    conn.commit()
    conn.close()

def use_premium_key(key, user_id):
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM premium_keys WHERE key = ? AND used_by IS NULL', (key,))
    key_data = cursor.fetchone()
    
    if key_data:
        cursor.execute('''
            UPDATE premium_keys 
            SET used_by = ?, used_date = ?
            WHERE key = ?
        ''', (user_id, datetime.now().isoformat(), key))
        conn.commit()
        conn.close()
        return key_data
    conn.close()
    return None

# Utility functions
def parse_duration(duration_str):
    try:
        duration_str = duration_str.lower()
        if 'day' in duration_str:
            days = int(''.join(filter(str.isdigit, duration_str.split('day')[0])))
            return days * 24 * 60 * 60
        elif 'hour' in duration_str:
            hours = int(''.join(filter(str.isdigit, duration_str.split('hour')[0])))
            return hours * 60 * 60
        elif 'min' in duration_str:
            minutes = int(''.join(filter(str.isdigit, duration_str.split('min')[0])))
            return minutes * 60
        elif 'sec' in duration_str:
            seconds = int(''.join(filter(str.isdigit, duration_str.split('sec')[0])))
            return seconds
        else:
            return int(duration_str)
    except:
        return 0

def format_duration(seconds):
    if seconds >= 86400:
        return f"{seconds // 86400} days"
    elif seconds >= 3600:
        return f"{seconds // 3600} hours"
    elif seconds >= 60:
        return f"{seconds // 60} minutes"
    else:
        return f"{seconds} seconds"

def format_file_size(bytes_size):
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_size < 1024.0:
            return f"{bytes_size:.2f} {unit}"
        bytes_size /= 1024.0
    return f"{bytes_size:.2f} TB"

# Bot Handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    create_user(user.id, user.username)
    
    welcome_text = f"""
🤖 Welcome to Python File Hosting Bot 🚀

Owner: {OWNER_NAME}

✨ Features:
• Host Python files seamlessly
• Real-time status monitoring
• Premium hosting plans
• Secure and reliable

🎁 Free Tier: 2 hostings for 23 hours
⭐ Premium: Unlimited possibilities!

Click Start Hosting to begin your journey!
    """
    
    keyboard = [
        [InlineKeyboardButton("🚀 Start Hosting", callback_data="start_hosting")],
        [InlineKeyboardButton("📊 My Status", callback_data="my_status"),
         InlineKeyboardButton("⭐ Go Premium", callback_data="go_premium")],
        [InlineKeyboardButton("🆘 Help", callback_data="help")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=reply_markup
    )

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    user_data = get_user(user_id)
    
    if query.data == "start_hosting":
        if user_data['is_blocked']:
            await query.edit_message_text("❌ You are blocked from using this bot.")
            return
            
        active_hostings = get_user_active_hostings(user_id)
        max_hostings = user_data['max_hostings']
        
        if active_hostings >= max_hostings:
            await query.edit_message_text(
                f"❌ You have reached your hosting limit ({active_hostings}/{max_hostings}).\n"
                f"Upgrade to premium for more hostings!"
            )
            return
            
        await query.edit_message_text(
            "📤 Send your Python (.py) file\n\n"
            "Please upload your Python file and I'll start hosting it immediately!\n\n"
            "💡 For continuous hosting, your script should:\n"
            "• Use while True loops\n" 
            "• Run web servers (Flask, FastAPI)\n"
            "• Not exit immediately"
        )
        
    elif query.data == "my_status":
        active_hostings = get_user_active_hostings(user_id)
        user_hostings = get_all_hostings()
        user_hostings = [h for h in user_hostings if h[1] == user_id]
        
        status_text = f"""
📊 Your Hosting Status

👤 User: @{query.from_user.username or 'N/A'}
🎯 Tier: {'⭐ PREMIUM' if user_data['is_premium'] else '🎁 FREE'}
📁 Active Hostings: {active_hostings}/{user_data['max_hostings']}
🕒 Free Hostings Left: {user_data['free_hostings_left']}

"""
        if user_data['is_premium'] and user_data['premium_expiry']:
            expiry = datetime.fromisoformat(user_data['premium_expiry'])
            remaining = expiry - datetime.now()
            status_text += f"⭐ Premium expires in: {format_duration(remaining.total_seconds())}\n"

        if user_hostings:
            status_text += "\n📂 Your Hosted Files:\n"
            for hosting in user_hostings[:5]:
                start_time = datetime.fromisoformat(hosting[4])
                duration = datetime.now() - start_time
                data_used = format_file_size(hosting[7])
                status_icon = "🟢" if hosting[5] == 'running' else "🔴"
                process_info = hosting_manager.get_hosting_stats(hosting[6])
                running_status = "🟢 RUNNING" if process_info and process_info['running'] else "🔴 STOPPED"
                status_text += f"{status_icon} {hosting[2]} - {running_status}\n"
                status_text += f"   ⏰ Uptime: {format_duration(duration.total_seconds())}\n"
                status_text += f"   📊 Data: {data_used}\n\n"

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="back_to_main")]]
        await query.edit_message_text(
            status_text,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
    elif query.data == "go_premium":
        await query.edit_message_text(
            "⭐ Go Premium\n\n"
            "To get premium access, you need a premium key.\n\n"
            "Contact admin for premium keys or use:\n"
            "/redeem <key> to activate premium"
        )
        
    elif query.data == "help":
        help_text = f"""
🆘 Help Guide

How to use:
1. Click 'Start Hosting'
2. Send your Python (.py) file
3. Bot will host it automatically
4. Monitor status with /mystatus

💡 For proper hosting, your Python file should:
• Run continuously (use while loops)
• Handle errors properly  
• Not exit immediately
• Use web frameworks like Flask/FastAPI

Free Tier:
• 2 hostings maximum
• 23 hours duration each

Premium Features:
• More concurrent hostings
• Longer duration
• Priority support

Commands:
/start - Start the bot
/mystatus - Check your hostings
/redeem <key> - Activate premium

Admin: {OWNER_NAME}
        """
        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data="back_to_main")]]
        await query.edit_message_text(
            help_text,
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
    elif query.data == "back_to_main":
        welcome_text = f"""
🤖 Welcome to Python File Hosting Bot 🚀

Owner: {OWNER_NAME}

✨ Features:
• Host Python files seamlessly
• Real-time status monitoring
• Premium hosting plans
• Secure and reliable

🎁 Free Tier: 2 hostings for 23 hours
⭐ Premium: Unlimited possibilities!

Click Start Hosting to begin your journey!
        """
        
        keyboard = [
            [InlineKeyboardButton("🚀 Start Hosting", callback_data="start_hosting")],
            [InlineKeyboardButton("📊 My Status", callback_data="my_status"),
             InlineKeyboardButton("⭐ Go Premium", callback_data="go_premium")],
            [InlineKeyboardButton("🆘 Help", callback_data="help")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await query.edit_message_text(
            welcome_text,
            reply_markup=reply_markup
        )

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    document = update.message.document
    
    if not document.file_name.endswith('.py'):
        await update.message.reply_text("❌ Please send only Python (.py) files.")
        return
    
    user_data = get_user(user.id)
    if user_data['is_blocked']:
        await update.message.reply_text("❌ You are blocked from using this bot.")
        return
    
    active_hostings = get_user_active_hostings(user.id)
    if active_hostings >= user_data['max_hostings']:
        await update.message.reply_text(
            f"❌ You have reached your hosting limit ({active_hostings}/{user_data['max_hostings']})."
        )
        return
    
    # Download file
    file = await context.bot.get_file(document.file_id)
    file_path = f"hosted_files/{user.id}_{int(time.time())}_{document.file_name}"
    os.makedirs("hosted_files", exist_ok=True)
    
    await file.download_to_drive(file_path)
    
    # Check if file is valid Python
    try:
        with open(file_path, 'r') as f:
            content = f.read()
        
        # Basic Python syntax check
        compile(content, document.file_name, 'exec')
            
    except Exception as e:
        await update.message.reply_text(f"❌ Invalid Python file: {e}")
        try:
            os.remove(file_path)
        except:
            pass
        return
    
    # Start hosting
    process_id = hosting_manager.start_hosting(file_path, user.id, document.file_name)
    
    if process_id:
        # Update database
        if not user_data['is_premium']:
            conn = sqlite3.connect('bot_data.db')
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET free_hostings_left = free_hostings_left - 1 WHERE user_id = ?', (user.id,))
            conn.commit()
            conn.close()
        
        add_hosting_record(user.id, document.file_name, document.file_id, process_id)
        
        # Store in channel
        try:
            await context.bot.send_document(
                chat_id=CHANNEL_ID,
                document=document.file_id,
                caption=f"File: {document.file_name}\nUser: @{user.username or 'N/A'}\nTime: {datetime.now()}"
            )
        except Exception as e:
            logger.error(f"Error storing in channel: {e}")
        
        await update.message.reply_text(
            f"✅ Hosting Started Successfully!\n\n"
            f"📁 File: {document.file_name}\n"
            f"🚀 Status: Running\n"
            f"⏰ Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"🆔 Process ID: {process_id}\n"
            f"📊 Use /mystatus to monitor\n\n"
            f"Happy Coding! 🎉"
        )
        
        # Send status update after 5 seconds
        await asyncio.sleep(5)
        stats = hosting_manager.get_hosting_stats(process_id)
        if stats:
            status_msg = f"📊 Status Update for {document.file_name}:\n"
            status_msg += f"🟢 Running: {stats['running']}\n"
            status_msg += f"📊 Data Used: {format_file_size(stats['data_used'])}\n"
            if not stats['running']:
                status_msg += f"\n⚠️ Script stopped. Make sure your script runs continuously!\n"
            await update.message.reply_text(status_msg)
        
    else:
        await update.message.reply_text("❌ Failed to start hosting. Please check your Python file and try again.")
        try:
            os.remove(file_path)
        except:
            pass

# Admin Commands
async def generate_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if len(context.args) != 3:
        await update.message.reply_text(
            "Usage: /gen <key> <max_hostings> <duration>\n\n"
            "Examples:\n"
            "/gen maut 3 3day\n"
            "/gen premium 5 60min\n"
            "/gen vip 10 1hours"
        )
        return
    
    key_name = context.args[0]
    max_hostings = int(context.args[1])
    duration_str = context.args[2]
    
    duration_seconds = parse_duration(duration_str)
    
    if duration_seconds == 0:
        await update.message.reply_text("❌ Invalid duration format.")
        return
    
    create_premium_key(key_name, max_hostings, duration_seconds)
    
    await update.message.reply_text(
        f"✅ Premium Key Generated!\n\n"
        f"🔑 Key: {key_name}\n"
        f"📁 Max Hostings: {max_hostings}\n"
        f"⏰ Duration: {format_duration(duration_seconds)}\n\n"
        f"Users can redeem with: /redeem {key_name}"
    )

async def admin_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    hostings = get_all_hostings()
    active_hostings = [h for h in hostings if h[5] == 'running']
    
    # Get user stats
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM users')
    total_users = cursor.fetchone()[0]
    cursor.execute('SELECT COUNT(*) FROM users WHERE is_premium = 1')
    premium_users = cursor.fetchone()[0]
    conn.close()
    
    status_text = f"""
📊 Admin Dashboard 👑

👥 Total Users: {total_users}
⭐ Premium Users: {premium_users}
🚀 Active Hostings: {len(active_hostings)}

Recent Hostings:
"""
    
    for hosting in hostings[:10]:
        username = hosting[8] or 'Unknown' if len(hosting) > 8 else 'Unknown'
        start_time = datetime.fromisoformat(hosting[4])
        duration = datetime.now() - start_time
        data_used = format_file_size(hosting[7])
        status_icon = "🟢" if hosting[5] == 'running' else "🔴"
        status_text += f"{status_icon} {hosting[2]} by @{username} - {format_duration(duration.total_seconds())} - {data_used}\n"
    
    await update.message.reply_text(status_text)

async def user_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    conn = sqlite3.connect('bot_data.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users ORDER BY join_date DESC LIMIT 20')
    users = cursor.fetchall()
    conn.close()
    
    user_text = "👥 Recent Users\n\n"
    
    for user_data in users:
        status = "🔴 BLOCKED" if user_data[7] else ("⭐ PREMIUM" if user_data[4] else "🎁 FREE")
        user_text += f"👤 @{user_data[1] or 'N/A'} - {status}\n"
        user_text += f"   ID: {user_data[0]} | Max Hostings: {user_data[6]}\n\n"
    
    await update.message.reply_text(user_text)

async def block_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /block <user_id>")
        return
    
    try:
        user_id = int(context.args[0])
        conn = sqlite3.connect('bot_data.db')
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET is_blocked = 1 WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()
        
        await update.message.reply_text(f"✅ User {user_id} has been blocked.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")

async def unblock_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /unblock <user_id>")
        return
    
    try:
        user_id = int(context.args[0])
        conn = sqlite3.connect('bot_data.db')
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET is_blocked = 0 WHERE user_id = ?', (user_id,))
        conn.commit()
        conn.close()
        
        await update.message.reply_text(f"✅ User {user_id} has been unblocked.")
    except ValueError:
        await update.message.reply_text("❌ Invalid user ID.")

async def stop_hosting(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user.id not in ADMIN_IDS:
        await update.message.reply_text("❌ Admin only command.")
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /stop <process_id>")
        return
    
    process_id = context.args[0]
    if hosting_manager.stop_hosting(process_id):
        await update.message.reply_text(f"✅ Stopped hosting process {process_id}")
    else:
        await update.message.reply_text(f"❌ Could not stop process {process_id}")

async def redeem_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not context.args:
        await update.message.reply_text("Usage: /redeem <premium_key>")
        return
    
    key = context.args[0]
    key_data = use_premium_key(key, user.id)
    
    if key_data:
        max_hostings = key_data[1]
        duration_seconds = key_data[2]
        
        update_user_premium(user.id, max_hostings, duration_seconds)
        
        await update.message.reply_text(
            f"🎉 Premium Activated!\n\n"
            f"⭐ Welcome to Premium Tier!\n"
            f"📁 Max Concurrent Hostings: {max_hostings}\n"
            f"⏰ Duration: {format_duration(duration_seconds)}\n\n"
            f"Thank you for upgrading! 🚀"
        )
    else:
        await update.message.reply_text("❌ Invalid or already used premium key.")

async def user_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_data = get_user(user.id)
    active_hostings = get_user_active_hostings(user.id)
    
    status_text = f"""
📊 Your Hosting Status

👤 User: @{user.username or 'N/A'}
🎯 Tier: {'⭐ PREMIUM' if user_data['is_premium'] else '🎁 FREE'}
📁 Active Hostings: {active_hostings}/{user_data['max_hostings']}
🆓 Free Hostings Left: {user_data['free_hostings_left']}
"""
    
    if user_data['is_premium'] and user_data['premium_expiry']:
        expiry = datetime.fromisoformat(user_data['premium_expiry'])
        remaining = expiry - datetime.now()
        status_text += f"⭐ Premium expires in: {format_duration(remaining.total_seconds())}\n"
    
    # Get user's hostings
    hostings = get_all_hostings()
    user_hostings = [h for h in hostings if h[1] == user.id]
    
    if user_hostings:
        status_text += "\n📂 Your Hostings:\n"
        for hosting in user_hostings[:5]:
            start_time = datetime.fromisoformat(hosting[4])
            duration = datetime.now() - start_time
            data_used = format_file_size(hosting[7])
            status_icon = "🟢" if hosting[5] == 'running' else "🔴"
            process_info = hosting_manager.get_hosting_stats(hosting[6])
            running_status = "🟢 RUNNING" if process_info and process_info['running'] else "🔴 STOPPED"
            status_text += f"{status_icon} {hosting[2]} - {running_status}\n"
            status_text += f"   ⏰ Uptime: {format_duration(duration.total_seconds())}\n"
            status_text += f"   📊 Data: {data_used}\n\n"
    
    await update.message.reply_text(status_text)

async def send_sample(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send a sample Python file that runs continuously"""
    sample_code = '''#!/usr/bin/env python3
import time
import requests
from datetime import datetime

print("🚀 Hosting Bot Sample Script Started!")
print(f"⏰ Start Time: {datetime.now()}")

counter = 0
try:
    while True:
        counter += 1
        print(f"🔁 Cycle {counter} - Still running...")
        
        # Try to make a web request
        try:
            response = requests.get("https://httpbin.org/json", timeout=10)
            print(f"🌐 Web request successful: Status {response.status_code}")
        except Exception as e:
            print(f"🌐 Web request failed: {e}")
        
        # Wait before next cycle
        print("💤 Sleeping for 60 seconds...")
        time.sleep(60)
        
except KeyboardInterrupt:
    print("🛑 Script stopped by user")
except Exception as e:
    print(f"❌ Error: {e}")
finally:
    print("🔚 Script ended")
'''

    with open("sample_hosting.py", "w") as f:
        f.write(sample_code)
    
    with open("sample_hosting.py", "rb") as f:
        await update.message.reply_document(
            document=f,
            filename="sample_hosting.py",
            caption="📝 Sample Hosting File\n\n"
                   "This script runs continuously and will host properly!\n"
                   "Send this file to test the hosting feature."
        )
    
    # Clean up
    try:
        os.remove("sample_hosting.py")
    except:
        pass

def main():
    # Create necessary directories
    os.makedirs("hosted_files", exist_ok=True)
    
    try:
        # Initialize bot with compatible approach
        application = Application.builder().token(BOT_TOKEN).build()
        
        # Add handlers
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("gen", generate_key))
        application.add_handler(CommandHandler("status", admin_status))
        application.add_handler(CommandHandler("user", user_list))
        application.add_handler(CommandHandler("block", block_user))
        application.add_handler(CommandHandler("unblock", unblock_user))
        application.add_handler(CommandHandler("stop", stop_hosting))
        application.add_handler(CommandHandler("redeem", redeem_key))
        application.add_handler(CommandHandler("mystatus", user_status))
        application.add_handler(CommandHandler("sample", send_sample))
        
        application.add_handler(CallbackQueryHandler(handle_callback))
        application.add_handler(MessageHandler(filters.Document.ALL, handle_document))
        
        # Start bot
        print("🤖 Bot is running...")
        print("📊 Hosting Manager initialized")
        print("💾 Database ready")
        application.run_polling()
        
    except Exception as e:
        print(f"❌ Error starting bot: {e}")
        logger.error(f"Failed to start bot: {e}")

if __name__ == '__main__':
    main()
