# -*- coding: utf-8 -*-
import math
import os
import sys
import unittest
import random

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
import LoraScopeBoxGeometry as g


def lines(rect, z=0):
    pts = [p + (z,) for p in g.corners(rect)]
    return [(pts[i], pts[(i+1)%4]) for i in range(4)]


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.rect = g.rectangle((400, -700), (math.cos(.6), math.sin(.6)), 80, 25)

    def test_rotated_four_lines(self):
        got = g.rectangle_from_lines(lines(self.rect))
        self.assertTrue(g.same_points(g.corners(got), g.corners(self.rect)))

    def test_scrambled_reversed_lines(self):
        ls = lines(self.rect)
        got = g.rectangle_from_lines([ls[2][::-1], ls[0], ls[3][::-1], ls[1]])
        self.assertTrue(g.same_points(g.corners(got), g.corners(self.rect)))

    def test_open_boundary_rejected(self):
        ls = lines(self.rect)
        ls[0] = (ls[0][0], (ls[0][1][0]+.05, ls[0][1][1], 0))
        with self.assertRaises(ValueError):
            g.rectangle_from_lines(ls)

    def test_three_lines_rejected(self):
        with self.assertRaises(ValueError):
            g.rectangle_from_lines(lines(self.rect)[:3])

    def test_duplicate_edge_rejected(self):
        ls = lines(self.rect)
        ls[1] = ls[0]
        with self.assertRaises(ValueError):
            g.rectangle_from_lines(ls)

    def test_bowtie_rejected(self):
        pts = [p+(0,) for p in g.corners(self.rect)]
        with self.assertRaises(ValueError):
            g.rectangle_from_lines([(pts[0],pts[2]),(pts[2],pts[1]),(pts[1],pts[3]),(pts[3],pts[0])])

    def test_nonrectangular_rejected(self):
        pts = [(0,0,0),(10,0,0),(9,6,0),(0,6,0)]
        with self.assertRaises(ValueError):
            g.rectangle_from_lines([(pts[i],pts[(i+1)%4]) for i in range(4)])

    def test_noncoplanar_rejected(self):
        ls = lines(self.rect)
        ls[0] = (ls[0][0][:2]+(1,), ls[0][1])
        with self.assertRaises(ValueError):
            g.rectangle_from_lines(ls)

    def test_three_points_projection(self):
        got = g.rectangle_from_three((0,0,0),(10,0,0),(22,4,0))
        self.assertEqual(got['center'],(5,2))
        self.assertEqual(got['width'],4)

    def test_three_points_other_side(self):
        got = g.rectangle_from_three((0,0,0),(10,0,0),(-2,-4,0))
        self.assertEqual(got['center'],(5,-2))
        self.assertEqual(got['width'],4)

    def test_three_points_collinear(self):
        with self.assertRaises(ValueError):
            g.rectangle_from_three((0,0,0),(10,0,0),(20,0,0))

    def test_three_points_duplicate(self):
        with self.assertRaises(ValueError):
            g.rectangle_from_three((0,0,0),(0,0,0),(20,0,0))

    def test_scope_box_actual_corners(self):
        pts = [p+(z,) for z in [-3,60] for p in g.corners(self.rect)]
        box = g.box_from_points(pts * 3)
        self.assertEqual(box['bottom'],-3)
        self.assertEqual(box['top'],60)
        self.assertTrue(g.same_points(g.corners(box['rect']),g.corners(self.rect)))

    def test_nonvertical_box_rejected(self):
        pts = [p+(0,) for p in g.corners(self.rect)] + [(p[0]+1,p[1],5) for p in g.corners(self.rect)]
        with self.assertRaises(ValueError):
            g.box_from_points(pts)

    def test_extra_geometry_rejected(self):
        pts = [p+(z,) for z in [0,20] for p in g.corners(self.rect)] + [(0,0,12)]
        with self.assertRaises(ValueError):
            g.box_from_points(pts)

    def test_fit_rotation_randomized(self):
        rng = random.Random(42)
        for i in range(300):
            a, b = rng.uniform(-math.pi,math.pi), rng.uniform(-math.pi,math.pi)
            length,width = rng.uniform(6,100),rng.uniform(2,5)
            c = (rng.uniform(-20000,20000),rng.uniform(-20000,20000))
            source = g.rectangle(c,(math.cos(a),math.sin(a)),length,width)
            target = g.rectangle(c,(math.cos(b),math.sin(b)),width,length)
            delta = g.fit_rotation(source,target)
            self.assertTrue(g.same_points(g.corners(g.rotate_rect(source,delta)),g.corners(target)))
            self.assertLessEqual(abs(delta),math.pi/2+1e-12)

    def test_fit_different_dimensions_rejected(self):
        wrong = g.rectangle(self.rect['center'],(1,0),self.rect['length']+1,self.rect['width'])
        with self.assertRaises(ValueError):
            g.fit_rotation(wrong,self.rect)

    def test_fit_square(self):
        source = g.rectangle((0,0),(1,0),30,30)
        target = g.rotate_rect(source,math.radians(90))
        self.assertAlmostEqual(g.fit_rotation(source,target),0)

    def test_align_long_edge(self):
        box = g.rectangle((0,0),(1,0),10,5)
        delta = g.align_rotation(box,(0,1),'long',0)
        self.assertAlmostEqual(abs(delta),math.pi/2)

    def test_align_short_edge(self):
        box = g.rectangle((0,0),(1,0),10,5)
        self.assertAlmostEqual(g.align_rotation(box,(0,1),'short',0),0)

    def test_align_nearest_axis(self):
        box = g.rectangle((0,0),(1,0),10,5)
        self.assertAlmostEqual(g.align_rotation(box,(0,1),'nearest',0),0)

    def test_align_with_offset(self):
        box = g.rectangle((0,0),(1,0),10,5)
        self.assertAlmostEqual(g.align_rotation(box,(1,0),'long',30),math.pi/6)

    def test_edge_shift_offset(self):
        box = g.rectangle((0,0),(1,0),10,6)
        delta = g.edge_shift(box,(0,10),(1,0),2.0)
        self.assertAlmostEqual(delta[0],0)
        self.assertAlmostEqual(delta[1],9)

    def test_level_offsets(self):
        lo,hi = g.vertical(0,-500,18000/304.8,1000)
        self.assertAlmostEqual(lo*304.8,-500)
        self.assertAlmostEqual(hi*304.8,19000)
        self.assertAlmostEqual((hi-lo)*304.8,19500)

    def test_invalid_vertical_extents(self):
        with self.assertRaises(ValueError):
            g.vertical(10,0,2,0)

    def test_nonfinite_values(self):
        for value in ['NaN','Infinity','abc']:
            with self.assertRaises(ValueError):
                g.vertical(0,value,20,0)

    def test_corner_match_not_aabb(self):
        source = g.rectangle((0,0),(1,0),10,10)
        target = g.rotate_rect(source,math.pi/4)
        self.assertFalse(g.same_points(g.corners(source),g.corners(target)))

    def test_tolerance_boundary(self):
        source = g.rectangle((0,0),(1,0),10,6)
        target = g.rectangle((g.DIM_TOL/2,0),(1,0),10,6)
        self.assertTrue(g.same_points(g.corners(source),g.corners(target)))

if __name__ == '__main__':
    unittest.main()
