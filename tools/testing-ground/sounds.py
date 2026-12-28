# sounds.py: cut the range's sound effects from the full recordings. name: source, start s, length s
import glob,subprocess,numpy as np,wave,os
D='/home/hapi/Downloads/'; O='/mnt/data/HAPITECH_AI/projects/hapitech-range/static/testing-ground/sounds/'; os.makedirs(O,exist_ok=True)
G,S,M,K,R='a_9mm_pistol_gunshot_#','a_pistol_safety_clic_#','a_pistol_magazine_be_#1','a_metalpolymor_click_#2','a_pistol_slider_rack_#'
for n,(f,a,l) in dict(shot1=(G+'1',0,1.3),shot2=(G+'2',0,1.3),dry=(K,.22,.25),click1=(S+'1',.07,.12),click2=(S+'2',0,.12),back1=(R+'1',.165,.22),home1=(R+'1',.455,.19),back2=(R+'2',.2,.27),home2=(R+'2',1.33,.21),magout=(M,.3,.26),magin=(M,.58,.27)).items():
    src,=[p for p in glob.glob(D+'*.wav') if os.path.basename(p).startswith(f)]
    x=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-i',src,'-ac','1','-ar','44100','-f','f32le','-'],capture_output=True,check=True).stdout,np.float32)
    x=x[int(a*44100):int((a+l)*44100)].copy(); x*=.89/np.abs(x).max(); e=int(.03*44100); x[-e:]*=np.linspace(1,0,e)
    if a: x[:88]*=np.linspace(0,1,88)
    w=wave.open(O+n+'.wav','wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes((x*32767).astype('<i2').tobytes()); w.close()
    print(n,'KB',os.path.getsize(O+n+'.wav')//1024,'peak at frame',round(np.abs(x).argmax()/44100*60,1))
