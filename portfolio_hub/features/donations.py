"""Optional one-time support through a provider-hosted payment link."""
import hmac
import time
from contextlib import closing
from .support_recognition import donation_checkout
from .payments import checkout_url
from flask import abort, redirect, render_template, request

DONATION_TERMS='donation-v2'


def register_donations(app,db,csrf,profile_actor):
    @app.route('/donate',methods=['GET','POST'])
    def donate():
        link=checkout_url(db,'donation')
        configured=bool(link)
        if request.method=='POST':
            if (not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode())
                    or request.form.get('agree')!=DONATION_TERMS):abort(403)
            if not configured:abort(503,'Donation checkout is unavailable.')
            with closing(db()) as c,c:
                kid,_=profile_actor(c)
                if kid and kid!='owner':
                    link=donation_checkout(c,link,kid,time.time())
            return redirect(link,303)
        return render_template('donate.html',title='Support Nexovia Hub',csrf=csrf(),configured=configured,version=DONATION_TERMS)
