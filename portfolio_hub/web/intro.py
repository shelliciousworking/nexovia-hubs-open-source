"""Build the introduction, its original score and matching captions."""
from array import array
import math
from pathlib import Path
import sys
import wave
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont
from imageio_ffmpeg import get_ffmpeg_exe

from .tour_video import wrapped, media_environment


SLIDE_SECONDS = 9
TOUR = (
    ('Start with a template', 'Pick a starting layout, add your own sections and preview your work before sharing it.', (
        'Blank - start with an empty portfolio',
        'Hobbyist - keep track of interests and works in progress',
        'Creator - collect media, projects and links',
    )),
    ('Art and audio', 'Share finished work or show how you made it.', (
        'Art & Creative - share artwork, timelapses and commissions',
        'Music & Audio - add tracks, projects and commissions',
        'Creator Team - work on shared projects, media and updates',
    )),
    ('Photography and video', 'Give each gallery, production or reel its own space.', (
        'Photography - arrange photo series and selected shoots',
        'Videographer - share a showreel, productions and services',
        'Animator - show animation reels and storyboards',
    )),
    ('Writing and publishing', 'Share readable samples and give visitors a way to find the rest of your work.', (
        'Writer - organise samples, drafts and published work',
        'Journalist - collect reporting, bylines and coverage areas',
        'Manga Artist - share sample pages and current projects',
        'Publisher - list your catalogue and submission guidelines',
    )),
    ('Design and handmade work', 'Use each project to explain your process and decisions.', (
        'Designer - show visual work and your design process',
        'Product Designer - share case studies, research and prototypes',
        'Architect - document built work, concepts and site studies',
        'Craftsman - explain your materials and techniques',
    )),
    ('Engineering and software', 'Keep technical decisions and progress together.', (
        'Engineering & Maker - record builds, certificates and tasks',
        'Developer - organise software, code samples and technical notes',
        'Creative Developer - share experiments and prototypes',
        'Development Team - keep shared software work in one workspace',
    )),
    ('Professional work', 'Make it easy for clients and teammates to understand what you do.', (
        'Professional - document projects in structured sections',
        'Professional Team - share a project workspace',
        'Freelancer - list services, past work and availability',
        'Consultant - explain your practice and client outcomes',
    )),
    ('Business and opportunities', 'Help visitors find your services or take the next step.', (
        'Business Profile - introduce your services and team',
        'Nonprofit - share your programs and how to get involved',
        'Sales Catalogue - list items and receive private enquiries',
        'Job Application - post openings or show you are seeking work',
    )),
    ('Education and challenges', 'Choose a workspace for learning, research or competition.', (
        'Education - share resources and manage class assignments',
        'Student - organise coursework, projects and certificates',
        'Researcher - share papers, datasets and methods',
    )),
    ('FIRST team portfolios', 'Show your work here. Check the current FIRST rules and submit separately.', (
        'FIRST Tech Challenge - share engineering decisions and tests',
        'FIRST Robotics Competition - strategy and impact (experimental)',
        'FIRST LEGO League - projects and teamwork (experimental)',
        'Invite teammates, attach a PDF and request an award review',
    )),
    ('Choose how to sign in', 'Use Single sign-on after connecting Google or GitHub to your creator account.', (
        'User login - enter your Nexovia username and password',
        'Account creation - activate an invitation or apply as a creator',
        'Single sign-on - use your linked provider',
        'School - open the separate school sign-in',
    )),
)


def cue_time(seconds):
    return f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}.000'


def write_score(path, duration):
    """Render a quiet lounge instrumental with soft keys and bass."""
    rate=22050
    beat=.68
    bar=4*beat
    chords=((48,55,59,62,64),(45,52,55,59,60),(50,57,60,64,65),(43,53,57,59,62),
            (48,55,59,62,64),(52,59,62,65,67),(45,55,59,61,64),(50,57,60,64,65))
    melody=((76,79,74),(72,76,71),(74,77,76),(71,74,69),
            (76,74,79),(74,79,77),(76,73,71),(69,72,74))
    samples=[0.0]*(duration*rate)

    def note(midi, start, length, volume):
        frequency=440*2**((midi-69)/12)
        begin=int(start*rate)
        total=min(int(length*rate),len(samples)-begin)
        for i in range(total):
            t=i/rate
            phase=2*math.pi*frequency*t
            envelope=min(1,t/.025,(total-i)/(.22*rate))*math.exp(-2.1*t/length)
            samples[begin+i]+=volume*envelope*(math.sin(phase)+.15*math.sin(2*phase)+.04*math.sin(3*phase))

    for count in range(math.ceil(duration/bar)):
        start=count*bar
        chord=chords[count%len(chords)]
        note(chord[0]-12,start,1.3,630)
        note(chord[1]-12,start+2*beat,1.1,510)
        for offset in (.3,1.6,2.7):
            for i,pitch in enumerate(chord[1:]):
                note(pitch,start+offset*beat+i*.016,1.12,245 if offset<2 else 175)
        for offset,pitch in zip((.72,1.9,3.2),melody[count%len(melody)]):
            note(pitch,start+offset*beat,.75,305)

    sound=array('h',(int(6*value*min(1,i/(rate*1.25),(len(samples)-i)/(rate*1.8)))
                     for i,value in enumerate(samples)))
    if sys.byteorder!='little':
        sound.byteswap()
    with wave.open(str(path),'wb') as audio:
        audio.setparams((1,2,rate,0,'NONE','not compressed'))
        audio.writeframes(sound.tobytes())


def render(folder):
    """Build the shipped H.264 tour offline with instrumental audio."""
    with TemporaryDirectory() as work:
        for index,(title,caption,labels) in enumerate(TOUR):
            frame=Image.new('RGB',(960,540),'#f5f0e9')
            d=ImageDraw.Draw(frame)
            def label(x,y,text,size,ink='#2e2925'):
                d.text((x,y),text,font=ImageFont.load_default(size=size),fill=ink)
            for i,color in enumerate(('#c95f7a','#996bb6','#637ebd')):
                d.ellipse((48+i*18,35,60+i*18,47),fill=color)
            label(109,27,'Nexovia Hub',23)
            label(47,76,title,43)
            d.rounded_rectangle((47,150,912,393),radius=18,fill='#fffcf8',outline='#d7ccc1',width=2)
            accent=('#486d70','#93495f','#356456','#534672','#3e5a72')[index%5]
            for i,text in enumerate(labels):
                y=173+i*54
                d.ellipse((70,y+10,79,y+19),fill=accent)
                size=27
                while d.textlength(text,font=ImageFont.load_default(size=size))>791:
                    size-=1
                label(97,y,text,size)
            font=ImageFont.load_default(size=25)
            for i,line in enumerate(wrapped(d,caption,font,860)):
                label(48,415+i*30,line,25)
            d.line((48,505,912,505),fill='#ded6cf',width=5)
            d.line((48,505,48+864*(index+1)//len(TOUR),505),fill=accent,width=5)
            frame.save(Path(work)/f'{index}.png')
        score=Path(work)/'background.wav'
        write_score(score,len(TOUR)*SLIDE_SECONDS)
        subprocess.run([get_ffmpeg_exe(),'-nostdin','-v','error','-y','-framerate',f'1/{SLIDE_SECONDS}','-i',str(Path(work)/'%d.png'),
                        '-i',str(score),'-c:a','aac','-b:a','32k','-shortest','-vf','fps=12,format=yuv420p','-c:v','libx264','-threads','1','-movflags','+faststart',
                        str(folder/'nexovia-tour.mp4')],check=True,env=media_environment())
    cues=['WEBVTT','']
    for i,(_,caption,_) in enumerate(TOUR):
        cues.extend([f'{cue_time(i*SLIDE_SECONDS)} --> {cue_time((i+1)*SLIDE_SECONDS)}',caption,''])
    (folder/'nexovia-tour.vtt').write_text('\n'.join(cues),encoding='utf-8')


if __name__=='__main__':
    render(Path(__file__).resolve().parents[2]/'static'/'intro')
