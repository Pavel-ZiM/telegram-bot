# -*- coding: utf-8 -*-
import os

BOT_TOKEN = os.environ.get('BOT_TOKEN', '8473309767:AAGoB_EtDU2KFuAQpl53N4sqPRMFTdos1rg')
SPREADSHEET_ID = os.environ.get('SPREADSHEET_ID', '1LmC8rE-PlLu-N2XAoVgyGrGQgntGQv-s4_YmGsJf3HM')
CREDS_PATH = os.environ.get('CREDS_PATH', r'C:\Users\New\Projects\Информационка_копия\credentials.json')
ADMIN_IDS = [int(x) for x in os.environ.get('ADMIN_IDS', '955619446').split(',') if x]
